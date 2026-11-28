# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SuperAdmin ML/AI sub-router."""

import logging

from api.error_details import unavailable_read
import math
import re
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException

from api.auth import TokenPayload

from ._shared import (
    DeployModelBody,
    MLControlBody,
    _log_superadmin_action,
    _require_superadmin,
    _utcnow,
    require_superadmin_2fa,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _live_drift_score() -> float | None:
    """Read the current feature-drift score from the drift monitor (Redis).

    Returns ``None`` when drift could not be measured — no Redis client, no
    ``ml:drift:status`` key (the monitor has never run), a malformed payload, a
    payload with no ``drift_score``, or an invalid/non-finite one.

    ``None``, not ``0.0``. This returned 0.0 for every one of those cases, and
    0.0 is the *best* value on this scale, so "the monitor is down" rendered as
    a green 0.000 beside a healthy model. The docstring here used to say the
    helper existed "so the dashboard never shows a hardcoded zero while real
    drift exists" — while being the hardcoded zero. Found by running the app:
    a booted server answered ``GET /ml/status`` with ``drift_score: 0.0`` and
    ``predictions_today: 0``, a no-drift verdict from a monitor that had never
    seen a prediction.

    Rule 2: an unmeasured value is absent, never best case. Callers must render
    absence as absence — see the ``drift_state`` field on ``/ml/status`` and
    ``/ml/models``.

    Still never raises: that part of the old contract was right.
    """
    try:
        import json as _json

        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if not rc:
            logger.warning("drift score unmeasured: no Redis client — the drift monitor cannot be read")
            return None
        raw = rc.get("ml:drift:status")
        if not raw:
            logger.warning("drift score unmeasured: ml:drift:status is empty — the drift monitor has not reported")
            return None
        score = _json.loads(raw).get("drift_score")
        if score is None:
            logger.warning("drift score unmeasured: ml:drift:status carries no drift_score field")
            return None
        if isinstance(score, bool):
            logger.warning("drift score unmeasured: boolean is not a measurement")
            return None
        value = float(score)
        if not math.isfinite(value) or value < 0:
            logger.warning("drift score unmeasured: value is non-finite or negative")
            return None
        return value
    except Exception as exc:
        # WARNING, not DEBUG. DEBUG is off in production, which is how four
        # alert call sites in this repository failed silently for months
        # (F248). A drift monitor that cannot be read is an operational fact.
        logger.warning("drift score unmeasured: could not read the drift monitor (%s)", exc)
        return None


# ── ML / AI ───────────────────────────────────────────────────────────────────


def _oos_accuracy_percent(raw: object) -> float | None:
    """Return a finite percent, or absence for malformed training metrics."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(cast(Any, raw))
    except (TypeError, ValueError, OverflowError):
        logger.warning("OOS accuracy is unmeasured: invalid registry or engine value")
        return None
    percent = value * 100 if value <= 1.0 else value
    if not math.isfinite(percent) or not 0.0 <= percent <= 100.0:
        logger.warning("OOS accuracy is unmeasured: value outside the finite 0–100 percent range")
        return None
    return round(percent, 2)


def _base_rate_fields(entry: dict | None) -> dict:
    """The accuracy's baseline, so a percentage is never shown as skill alone.

    ``accuracy`` on its own reads as quality. The shipped model's 57.34% was
    below always-predict-up on clean data (A0), and 2.2 points above it on the
    leaky window it was measured on. So every surface that shows the accuracy
    also carries:

      baseline_accuracy — always-majority accuracy on the SAME OOS window, as a
                          0–100 percent, or None when it was never recorded;
      beats_base_rate   — the promotion gate's own verdict
                          (``ml.oos_skill.skill_over_base_rate_check``): True
                          only when accuracy beats that baseline AND the AUC
                          lower bound is above 0.5; False when a baseline is
                          recorded but the rule fails; None when nothing was
                          measured — unknown is not "beats";
      metrics_caveat    — the registry's note on how far to trust the figures.
    """
    entry = entry or {}
    base = entry.get("oos_majority_baseline_accuracy")
    fields: dict = {
        "baseline_accuracy": None,
        "beats_base_rate": None,
        "metrics_caveat": entry.get("metrics_caveat"),
    }
    # The majority-class probability is a fraction in [0.5, 1.0], as the
    # promotion gate requires. A NaN, infinity or percentage-shaped value
    # must not become a reported baseline or a false skill verdict.
    if isinstance(base, int | float) and not isinstance(base, bool) and math.isfinite(base) and 0.5 <= base <= 1.0:
        from ml.oos_skill import skill_over_base_rate_check

        fields["baseline_accuracy"] = round(float(base) * 100, 2)
        fields["beats_base_rate"] = skill_over_base_rate_check(entry)[0]
    elif base is not None:
        logger.warning("OOS majority baseline is unmeasured: invalid probability")
    return fields


@router.get("/ml/status")
async def get_ml_status(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Return ML engine status in the shape the frontend MLStatus interface expects.

    MLStatus fields:
      status               — "healthy" | "degraded" | "unavailable"
      active_model         — name/id of the currently loaded model
      inference_latency_ms — most recent predict() wall-clock time in ms
      predictions_today    — total predict() calls since process start
      accuracy_7d          — the ACTIVE MODEL'S OUT-OF-SAMPLE accuracy from
                             training (0–100 scale). Despite the name this is
                             not a 7-day rolling live accuracy; nothing
                             computes one yet. The UI labels it "Training OOS Accuracy",
                             which is honest — the field name is the part that
                             lies, and renaming it is tracked separately.
      accuracy_measured    — whether the active engine supplied an OOS value;
                             a measured 0.0 is distinct from missing data.
      drift_score          — feature drift score, or null when drift could not
                             be measured. Read drift_state before this value.
      drift_state          — "measured" | "unmeasured". 0.0 is the best value
                             on the drift scale, so a number alone cannot carry
                             "the monitor is down"; this field does.
      accuracy_baseline    — always-majority accuracy on the same OOS window
                             (0–100), from the registry's declared entry; None
                             when never recorded. See ``_base_rate_fields``.
      beats_base_rate      — True / False / None (unmeasured).
      accuracy_baseline_source — the registry entry the baseline was read from,
                             so the figures name their model.
      accuracy_baseline_state  — that entry's state. "quarantined" means the
                             figures are on the record while the model may not
                             serve; the baseline is shown without implying the
                             model is trading.
    """
    result: dict = {
        "status": "unavailable",
        "active_model": "unknown",
        "inference_latency_ms": 0.0,
        "predictions_today": 0,
        "accuracy_7d": 0.0,
        "accuracy_measured": False,
        "drift_score": None,
        "drift_state": "unmeasured",
        "accuracy_baseline": None,
        "accuracy_baseline_source": None,
        "accuracy_baseline_state": None,
        "beats_base_rate": None,
    }

    # ── The accuracy's baseline, from the registry's declared entry ───────────
    try:
        from ml.model_registry import get_registry

        declared = get_registry().declared_identity()
        if declared is None:
            logger.warning("get_ml_status: the registry names no model identity; the baseline is unmeasured")
        else:
            declared_name, _declared_path, declared_entry = declared
            _base = _base_rate_fields(declared_entry)
            result["accuracy_baseline"] = _base["baseline_accuracy"]
            result["beats_base_rate"] = _base["beats_base_rate"]
            # The baseline belongs to a named record, and that record's state is
            # what decides whether it may serve. Both travel with the figures so
            # the tile cannot read as "this is what is trading" — a quarantined
            # incumbent still has a baseline, and saying so is not the same as
            # saying it is good enough to run.
            result["accuracy_baseline_source"] = declared_name
            result["accuracy_baseline_state"] = str(declared_entry.get("state") or "unknown")
    except Exception as exc:
        logger.warning("get_ml_status: registry unavailable for the accuracy baseline (%s)", exc)

    # ── Primary: InferenceEngine.health() ─────────────────────────────────────
    try:
        from ml.inference_engine import get_inference_engine

        engine = get_inference_engine()
        health = engine.health()

        engine_status = health.get("status", "unavailable")
        # Map engine status values → frontend-expected values
        if engine_status in ("ok", "healthy"):
            result["status"] = "healthy"
        elif engine_status == "degraded":
            result["status"] = "degraded"
        else:
            result["status"] = "unavailable"

        result["active_model"] = health.get("model_version") or health.get("model_id") or "unknown"
        result["inference_latency_ms"] = round(float(health.get("last_latency_ms", 0.0)), 2)
        result["predictions_today"] = int(health.get("predict_count", 0))

        # oos_accuracy is stored as a fraction (0–1); frontend shows as percentage
        oos_acc = _oos_accuracy_percent(health.get("oos_accuracy"))
        if oos_acc is not None:
            result["accuracy_7d"] = oos_acc
            result["accuracy_measured"] = True

    except Exception as exc:
        # WARNING, not DEBUG: this leaves every figure below at its default and
        # the status at "unavailable". An operator reading a dashboard of zeros
        # needs to be able to find out why.
        logger.warning("get_ml_status: inference engine unavailable (%s) — reporting defaults", exc)

    # ── Drift score from drift monitor (shared source of truth) ───────────────
    drift = _live_drift_score()
    result["drift_score"] = None if drift is None else round(drift, 4)
    result["drift_state"] = "unmeasured" if drift is None else "measured"

    return result


@router.get("/ml/models")
async def list_ml_models(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Return all registered model versions mapped to the MLModel interface.

    Registry entry fields → MLModel fields:
      name            → name
      state           → status  (active→active, staging→staged, retired→retired;
                                 legacy "production" also → active)
      oos_accuracy    → accuracy
      registered_at   → last_trained  (best available timestamp)
      promoted_at     → deployed_at
    """
    models = []

    # ── Primary: ModelRegistry manifest (versioned, SHA-256 integrity) ────────
    try:
        from ml.model_registry import get_registry, is_active_state

        registry = get_registry()
        versions = registry.list_versions()
        declared = registry.declared_identity()
        active_version = declared[0] if declared is not None else None

        # Pull live prediction counters from the inference engine if available
        predict_count_today = 0
        try:
            from ml.inference_engine import get_inference_engine

            predict_count_today = get_inference_engine()._predict_count
        except Exception:  # nosec B110  # noqa: S110
            pass

        # Live drift score from the drift monitor (applies to the model actually
        # serving inference). Previously every row was hardcoded to 0.0, which
        # made the dashboard show all models as zero-drift regardless of reality.
        active_drift = _live_drift_score()

        for name, info in versions.items():
            state = info.get("state", "staging")
            oos_acc = _oos_accuracy_percent(info.get("oos_accuracy"))
            # Map registry state → MLModel status values. The serving entry
            # says "active" (ml.model_registry.STATE_ACTIVE); this map knew
            # only the legacy "production", so the served model listed as
            # "staged".
            if is_active_state(state):
                status = "active"
            else:
                status = {"staging": "staged", "retired": "retired"}.get(state, "staged")

            # The active version gets the live prediction counter
            preds_today = predict_count_today if name == active_version else 0

            models.append(
                {
                    "name": name,
                    "version": info.get("sha256", "")[:8] or "1.0",
                    "status": status,
                    # oos_accuracy is stored as a fraction (0–1); the frontend
                    # AccuracyBar expects a 0–100 percent (matches accuracy_7d).
                    "accuracy": oos_acc if oos_acc is not None else 0.0,
                    "accuracy_measured": oos_acc is not None,
                    "last_trained": info.get("registered_at", _utcnow().isoformat()),
                    "predictions_today": preds_today,
                    # Only the serving (active) model has a live drift score.
                    # Staged and retired versions are not serving, so no drift
                    # has been measured for them — which is not the same as
                    # having measured zero drift. This row used to send 0.0 for
                    # both cases and the DriftBar painted it green.
                    "drift_score": (None if active_drift is None else round(active_drift, 4))
                    if name == active_version
                    else None,
                    "drift_state": (
                        ("unmeasured" if active_drift is None else "measured")
                        if name == active_version
                        else "not_serving"
                    ),
                    "deployed_at": info.get("promoted_at"),
                    **_base_rate_fields(info),
                }
            )
    except Exception as exc:
        logger.warning("list_ml_models: registry unavailable (%s) — falling back to a directory scan", exc)

    # ── Fallback: scan saved_models/ directory for .pkl files ─────────────────
    if not models:
        try:
            import pathlib

            saved_dir = pathlib.Path(__file__).parent.parent.parent / "ml" / "saved_models"
            for pkl in sorted(saved_dir.glob("*.pkl")):
                pkl.stat()
                models.append(
                    {
                        "name": pkl.stem,
                        "version": "1.0",
                        "status": "active",
                        "accuracy": 0.0,
                        "accuracy_measured": False,
                        "last_trained": _utcnow().replace(second=0, microsecond=0).isoformat(),
                        "predictions_today": 0,
                        # A .pkl found by scanning a directory has no drift
                        # measurement behind it at all.
                        "drift_score": None,
                        "drift_state": "unmeasured",
                        "deployed_at": None,
                        **_base_rate_fields(None),
                    }
                )
        except Exception as exc:
            logger.warning("list_ml_models: saved_models scan failed (%s) — the model list will be empty", exc)

    # ── Cross-entry integrity ────────────────────────────────────────────────
    #
    # The VERSION column shows sha256[:8]. Four entries in the shipped manifest
    # share one digest because they point at one file, so the table printed
    # "vdc7454d8" four times against four different model names — and two
    # different accuracies. Per-entry verification cannot see that; only a
    # comparison across entries can. Attach it so the page can say so instead of
    # rendering the contradiction as ordinary rows.
    integrity: dict = {"ok": True}
    try:
        from ml.model_registry import get_registry

        integrity = get_registry().audit_manifest()
        conflicted: set[str] = set()
        for conflict in integrity.get("metric_conflicts", []):
            conflicted.update(conflict["versions"])
        duplicated: dict[str, list[str]] = {}
        for names in integrity.get("duplicate_artifacts", {}).values():
            for n in names:
                duplicated[n] = [m for m in names if m != n]
        for model in models:
            name = model["name"]
            model["shares_artifact_with"] = duplicated.get(name, [])
            model["metrics_conflict"] = name in conflicted
    except Exception as exc:
        logger.debug("list_ml_models: manifest audit failed: %s", exc)

    return {"models": models, "integrity": integrity}


@router.post("/ml/retrain/{model_name}")
async def retrain_model(
    model_name: str,
    years: int = 8,
    oos_years: int = 3,
    horizon: int = 5,
    smoke: bool = False,
    no_macro: bool = False,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Queue a real per-model training job and report the job's recorded state.

    History matters here. The original implementation called the FastAPI route
    function ``api.ml.trigger_retrain`` directly, which raised a TypeError that was
    swallowed, and then answered ``retrain_queued``. Nothing was queued. It was
    then changed to return 501 with "no per-model training job is wired" — honest,
    and still not a runner. ``ops/training_job_runner`` is the runner.

    **This route reports what the runner RECORDED, never what was attempted.** The
    response state is read back from the job row, so a job that failed to start is
    reported as failed in the same response rather than as queued. The only strings
    that mean work is happening are the job's own ``queued``/``running`` states,
    and those come from the row, not from this function's optimism.

    Parameters are TYPED and bounded. The caller names a model and numbers; it
    never supplies a command line, so an authenticated call cannot become arbitrary
    execution as the service user. Promotion is not reachable from here: a
    successful job leaves reviewed artifacts in a per-job directory and nothing
    else.
    """
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", model_name or ""):
        raise HTTPException(status_code=422, detail="model_name must be a plain identifier")
    if not (1 <= int(years) <= 50):
        raise HTTPException(status_code=422, detail="years must be between 1 and 50")
    if not (1 <= int(oos_years) <= 20):
        raise HTTPException(status_code=422, detail="oos_years must be between 1 and 20")
    if not (1 <= int(horizon) <= 60):
        raise HTTPException(status_code=422, detail="horizon must be between 1 and 60")

    # Audited BEFORE the job exists. Starting a training run is an action whose
    # justification is the audit record, so it must not proceed unaudited.
    from ._shared import require_superadmin_audit

    require_superadmin_audit(
        user,
        "retrain_model",
        {"model": model_name, "years": years, "oos_years": oos_years, "horizon": horizon, "smoke": smoke},
    )

    try:
        from ops import training_job_runner as runner
    except Exception as exc:  # the runner is broken; say so rather than pretend
        logger.error("retrain_model %s: job runner unavailable: %s", model_name, exc)
        raise HTTPException(
            status_code=503,
            detail=f"Retrain unavailable: the training job runner could not be imported ({type(exc).__name__}). No job was queued.",
        ) from exc

    spec = runner.JobSpec(
        model_name=model_name,
        years=int(years),
        oos_years=int(oos_years),
        horizon=int(horizon),
        smoke=bool(smoke),
        no_macro=bool(no_macro),
    )
    try:
        job, created = runner.create_job(spec, requested_by=str(getattr(user, "sub", "") or ""))
    except Exception as exc:
        logger.error("retrain_model %s: could not record a job: %s", model_name, exc)
        raise HTTPException(
            status_code=503,
            detail=f"Retrain unavailable: the job could not be recorded ({type(exc).__name__}). No job was queued.",
        ) from exc

    if created:
        runner.start_job_thread(job)
        logger.info("retrain_model %s: queued %s", model_name, job.job_id)

    # Read the state back rather than describing the intent.
    recorded = runner.get_job(job.job_id) or job
    return {
        "status": recorded.state,
        "job_id": recorded.job_id,
        "model_name": recorded.model_name,
        "created": created,
        "already_running": not created,
        "artifact_dir": recorded.artifact_dir,
        "log_path": recorded.log_path,
        "detail": recorded.detail,
        "started_at": recorded.started_at,
        "finished_at": recorded.finished_at,
        "note": (
            "A successful job writes reviewable artifacts; it does NOT promote the "
            "model. Promotion is a separate, reviewed step."
        ),
    }


@router.get("/ml/retrain/jobs")
async def list_retrain_jobs(
    model_name: str | None = None,
    limit: int = 25,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Every recorded training job, so a caller can see what actually ran."""
    try:
        from ops import training_job_runner as runner
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"job runner unavailable: {exc}") from exc

    jobs = runner.list_jobs(model_name=model_name, limit=max(1, min(int(limit), 200)))
    return {"jobs": [job.to_dict() for job in jobs], "count": len(jobs)}


def _reload_registry_active_model() -> bool:
    """Use the engine's integrity-checked, registry-bound serving reload."""
    from ml.inference_engine import get_inference_engine

    reload_model = getattr(get_inference_engine(), "reload_model", None)
    return callable(reload_model) and reload_model() is True


def _is_rollback_candidate(name: str, info: dict, *, active: str | None) -> bool:
    """Whether an emergency rollback may restore this version.

    A rollback skips the promotion gates by design — it is meant to put back a
    model that *was* qualified and has since misbehaved. Two kinds of row are
    therefore not candidates, whatever their state says:

    * one whose evaluation is recorded as leakage-contaminated — it was never
      qualified, and restoring it would undo a quarantine without re-qualifying
      a single byte. Every row that shares the quarantined artifact would
      otherwise be restorable to `active` by one call;
    * one whose evidence is recorded as `none` — nothing was ever measured.
    """
    from ml.model_registry import STATE_RETIRED, is_active_state

    if name == active:
        return False
    if not (is_active_state(info.get("state")) or info.get("state") == STATE_RETIRED):
        return False
    promoted_at = info.get("promoted_at")
    if not isinstance(promoted_at, str) or not promoted_at.strip():
        return False
    if info.get("oos_leakage_contaminated") is True:
        return False
    return str(info.get("evidence") or "").strip().lower() != "none"


@router.post("/ml/deploy")
async def deploy_model(body: DeployModelBody, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """Promote one registered version and verify it is the active serving version.

    ``model`` is the registry key (the listing's ``name``). ``version`` is the
    label the operator reviewed: the listing's displayed label, which is the
    first 8 characters of the artifact sha256, or "1.0" when none is recorded.
    A mismatched label is refused, so the deploy cannot silently target an
    artifact other than the one shown. Unknown keys are refused before any
    mutation. Success is claimed only when the registry's active pointer equals
    the requested key after promotion and the serving reload is verified (D-2).
    """
    _log_superadmin_action(user, "deploy_model", f"{body.model}@{body.version}")
    key = body.model.strip()
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        versions = registry._load().get("versions", {})
        if not key or key not in versions:
            raise HTTPException(status_code=404, detail="Requested version is not registered.")
        shown_label = (versions[key].get("sha256") or "")[:8] or "1.0"
        if body.version.strip() != shown_label:
            raise HTTPException(
                status_code=422,
                detail="version does not match the registered version shown for this model.",
            )
        registry.promote(key)
        # active_version() returns the entry (no name key) and None when the
        # pointed-at entry is not in an active state, so verify both the pointer
        # and the entry state.
        pointer_ok = registry._load().get("active_version") == key
        if not pointer_ok or registry.active_version() is None:
            raise HTTPException(
                status_code=503,
                detail="Promotion did not make the requested version active. Nothing was reported as deployed.",
            )
        if not _reload_registry_active_model():
            raise HTTPException(
                status_code=503,
                detail="Registry promotion recorded, but serving reload was not verified.",
            )
        return {"ok": True, "model": key, "version": shown_label, "status": "deployed"}
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("deploy_model %s failed: %s", key, exc)
        raise HTTPException(status_code=500, detail="Deploy failed.") from exc


@router.post("/ml/rollback/{model_name}")
async def rollback_model(model_name: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    _log_superadmin_action(user, "rollback_model", model_name)
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        # Restore only an unchanged, previously qualified model. Staging is
        # deliberately excluded: emergency restore cannot bypass promotion.
        manifest = registry._load()
        versions = manifest.get("versions", {})
        active = manifest.get("active_version")
        candidates = [
            (name, info) for name, info in versions.items() if _is_rollback_candidate(name, info, active=active)
        ]
        if not candidates:
            excluded = [
                f"{name} ({'contaminated evidence' if info.get('oos_leakage_contaminated') is True else 'no measured evidence'})"
                for name, info in versions.items()
                if name != active
            ]
            raise HTTPException(
                status_code=404,
                detail=(
                    "No previous version available for rollback: " + ", ".join(sorted(excluded))
                    if excluded
                    else "No previous version available for rollback"
                ),
            )
        candidates.sort(key=lambda x: x[1]["promoted_at"], reverse=True)
        prev_name, _ = candidates[0]
        # Use rollback() which bypasses quality gates — this is an emergency
        # restore of a previously-validated model, not a new promotion.
        registry.rollback(prev_name)
        if not _reload_registry_active_model():
            raise HTTPException(
                status_code=503,
                detail="Registry rollback recorded, but serving reload was not verified.",
            )
        return {"ok": True, "model": model_name, "rolled_back_to": prev_name, "status": "rolled_back"}
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("rollback_model %s failed: %s", model_name, exc)
        raise HTTPException(status_code=500, detail="Rollback failed.") from exc


@router.get("/ml/metrics")
async def get_ml_metrics(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        from api.ml import get_accuracy

        result = await get_accuracy(user=user)
        if hasattr(result, "model_dump"):
            return result.model_dump()
        if hasattr(result, "dict"):
            return result.dict()
        if isinstance(result, dict):
            return result
        # A response model with neither serialiser is a contract break, not an absence of metrics;
        # `{}` was the page reading "no measurements" out of a measurement it had in its hand.
        raise TypeError(f"unexpected accuracy payload: {type(result).__name__}")
    except HTTPException:
        raise
    except Exception as exc:
        # `except Exception: return {}` also had no log line at all: an ML dashboard blanking was
        # undiagnosable from the server side as well as the client side.
        logger.error("get_ml_metrics: accuracy read failed: %s", exc, exc_info=True)
        raise unavailable_read("the model accuracy metrics", exc, control="get_ml_metrics") from exc


@router.get("/ml/rl/status")
async def get_rl_status(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        from api.ml import get_rl_status as _grl

        return await _grl(user=user)
    except Exception:
        return {
            "status": "unknown",
            "episode": 0,
            "total_reward": 0.0,
            "win_rate": 0.0,
            "last_updated": _utcnow().isoformat(),
            "model_version": "1.0",
        }


@router.post("/ml/rl/control")
async def rl_agent_control(body: MLControlBody, user: TokenPayload = Depends(_require_superadmin)) -> dict:
    valid = {"start", "pause", "stop", "reset"}
    if body.action not in valid:
        raise HTTPException(status_code=400, detail=f"action must be one of {valid}")
    _log_superadmin_action(user, "rl_control", body.action)
    try:
        from api.ml import control_rl_agent

        await control_rl_agent(body.action)
    except Exception as exc:
        logger.debug("rl_control %s: %s", body.action, exc)
    return {"ok": True, "action": body.action}


@router.get("/ml/training-jobs")
async def list_training_jobs(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Active and recent ML training jobs."""
    try:
        from ml.training_manager import get_training_manager

        mgr = get_training_manager()
        return {"jobs": mgr.list_jobs()}
    except Exception:  # nosec B110  # noqa: S110
        pass
    # Fallback: read from DB or return empty
    try:
        from database.connection import get_db_manager

        db_manager = get_db_manager()
        if db_manager:
            with db_manager.session() as db:
                from database.system_events import read_events
                from ml.training_manager import _job_from_event

                # This used to re-derive the row→dict mapping by hand, from the
                # same three non-existent columns as the manager above it. One
                # mapping now, in ml/training_manager.
                return {"jobs": [_job_from_event(rec) for rec in read_events(db, event_type="ml_training", limit=50)]}
    except Exception as exc:
        logger.warning("training_jobs db fallback failed: %s", exc)
    return {"jobs": []}


@router.get("/ml/ab-tests")
async def list_ab_tests(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Active A/B tests for ML models."""
    try:
        from ml.ab_testing import get_ab_test_manager

        mgr = get_ab_test_manager()
        return {"tests": mgr.list_tests()}
    except Exception:  # nosec B110  # noqa: S110
        pass
    try:
        from database.connection import get_db_manager

        db_manager = get_db_manager()
        if db_manager:
            with db_manager.session() as db:
                from database.system_events import read_events
                from ml.ab_testing import _test_from_event

                # As above: the hand-rolled copy also disagreed with the
                # manager's own shape, emitting "variant" where every other
                # producer emits "challenger".
                return {"tests": [_test_from_event(rec) for rec in read_events(db, event_type="ab_test", limit=20)]}
    except Exception as exc:
        logger.warning("ab_tests db fallback failed: %s", exc)
    return {"tests": []}


@router.get("/ml/drift")
async def get_model_drift(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    """Model drift metrics for all deployed models."""
    try:
        from ml.drift_detector import get_deployment_drift_report

        return await get_deployment_drift_report()
    except Exception as exc:
        logger.warning("prediction drift report unavailable: %s", exc)
    # No drift detector available and no real metrics to return.
    # Return an empty list rather than synthetic data — callers must handle
    # the empty case and prompt the operator to configure drift monitoring.
    return {
        "drift_reports": [],
        "total": 0,
        "message": "Drift detector unavailable. Configure ml.drift_detector to enable real drift metrics.",
        "last_checked": _utcnow().isoformat(),
    }


@router.get("/ml/explainability")
async def get_model_explainability(
    model: str = "advanced_oos",
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """SHAP / feature importance for a deployed model."""
    # Validate model name: only alphanumeric + underscore, max 64 chars
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", model):
        raise HTTPException(status_code=400, detail="Invalid model name")

    try:
        from ml.explainability import get_shap_values

        return get_shap_values(model)
    except Exception:  # nosec B110  # noqa: S110
        pass
    # Fallback: load model and compute basic feature importance
    try:
        import pickle
        from pathlib import Path

        _model_dir = Path("ml/saved_models").resolve()
        model_path = (_model_dir / f"{model}.pkl").resolve()
        # Confine path to the model directory to prevent traversal
        try:
            model_path.relative_to(_model_dir)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid model name") from None
        if model_path.exists():
            with open(model_path, "rb") as f:
                clf = pickle.load(f)  # nosec B301 — path-confined local model file
            if hasattr(clf, "feature_importances_"):
                features = getattr(clf, "feature_names_in_", [f"f{i}" for i in range(len(clf.feature_importances_))])
                importance = [
                    {"feature": str(feat), "importance": round(float(imp), 6)}
                    for feat, imp in sorted(
                        zip(features, clf.feature_importances_, strict=False), key=lambda x: x[1], reverse=True
                    )
                ]
                return {
                    "model": model,
                    "method": "feature_importances",
                    "features": importance[:20],
                    "computed_at": _utcnow().isoformat(),
                }
    except Exception as exc:
        logger.debug("explainability model load: %s", exc)
    return {
        "model": model,
        "method": "unavailable",
        "features": [],
        "computed_at": _utcnow().isoformat(),
        "note": "Model does not expose feature importances",
    }
