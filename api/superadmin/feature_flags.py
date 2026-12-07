# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SuperAdmin feature flags sub-router."""

import logging

from fastapi import APIRouter, Depends

from api.auth import TokenPayload

from ._shared import (
    SetFeatureFlagBody,
    SetUserFlagOverrideBody,
    _get_config_store,
    _log_superadmin_action,
    _require_superadmin,
)

from ._store import store_unavailable, sync_store

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Feature flags ─────────────────────────────────────────────────────────────


@router.get("/feature-flags")
async def get_feature_flags(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        from config.feature_flags import flags

        result = []
        for name, enabled in vars(flags).items():
            if name.startswith("_"):
                continue
            result.append(
                {
                    "name": name,
                    "enabled": bool(enabled),
                    "description": name.replace("_", " ").title(),
                    "env_var": f"FEATURE_{name.upper()}",
                    "rollout_pct": 100,
                    "user_overrides": 0,
                }
            )
        return {"flags": result}
    except Exception as exc:
        # An empty flag list reads as "no flags are defined", which is a claim about configuration
        # rather than about an outage — and it is the claim an operator acts on when deciding
        # whether a rollout is live. `logger.debug` was also below production's level, so the
        # failure left no trace at all. Reads whose whole answer is a measurement refuse in this
        # package (the alert and audit readers set that precedent), so this one does too.
        logger.error("feature_flags: could not be read: %s", exc, exc_info=True)
        from fastapi import HTTPException

        raise HTTPException(
            status_code=503,
            detail={
                "error": "feature_flags_unreadable",
                "note": (
                    f"The flag definitions could not be read ({exc.__class__.__name__}) — "
                    "this is not a claim that no flags exist."
                ),
            },
        ) from exc


@router.patch("/feature-flags/{flag_name}")
async def set_feature_flag(
    flag_name: str,
    body: SetFeatureFlagBody,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    from fastapi import HTTPException

    # Three separate failures used to answer the same `{"ok": true}`: the flag did not exist on the
    # config object, the store was absent, and the store write raised (at `logger.debug`). The
    # first is the expensive one — a flag nobody defined cannot be turned on, so the console shows
    # an enabled flag that no code reads, and the rollout looks live from the page that set it.
    legs: dict[str, str] = {}
    try:
        from config.feature_flags import flags
    except Exception as exc:
        logger.error("set_feature_flag: config module unavailable: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail={
                "error": "feature_flag_config_unavailable",
                "flag": flag_name,
                "detail": (
                    f"The flag definitions could not be loaded ({exc.__class__.__name__}); {flag_name} was NOT changed."
                ),
            },
        ) from exc

    if not hasattr(flags, flag_name):
        known = sorted(n for n in dir(flags) if not n.startswith("_"))
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_feature_flag",
                "flag": flag_name,
                "detail": (
                    f"There is no flag named {flag_name!r}, so nothing was enabled. Setting an "
                    "unknown flag would report a rollout that no code reads."
                ),
                "known_flags": known[:40],
            },
        )

    setattr(flags, flag_name, body.enabled)
    legs["runtime"] = "set"

    try:
        cs = _get_config_store()
    except Exception as exc:  # the factory raising is a different fact from "no store"
        cs = None
        legs["persisted"] = f"store_error: {exc.__class__.__name__}"
    if cs is None:
        legs.setdefault("persisted", "no_store")
    else:
        try:
            cs.set(f"feature_flag:{flag_name}", "1" if body.enabled else "0")
            legs["persisted"] = "written"
        except Exception as exc:
            logger.error("set_feature_flag: store write failed: %s", exc, exc_info=True)
            legs["persisted"] = f"write_failed: {exc.__class__.__name__}"

    _log_superadmin_action(user, "set_feature_flag", f"{flag_name}={body.enabled} legs={legs}")

    if legs["persisted"] != "written":
        # The in-process flag really did change, so this is not a refusal — it is the reason the
        # change is temporary. `ok: true` alone would be the same finding with a different verb:
        # "the fleet is now on X".
        return {
            "ok": True,
            "flag": flag_name,
            "enabled": body.enabled,
            "persisted": False,
            "legs": legs,
            "warning": (
                f"The flag is set in this process only ({legs['persisted']}). It will be lost on "
                "restart and other pods have not received it — do not read this as a rollout."
            ),
        }

    return {"ok": True, "flag": flag_name, "enabled": body.enabled, "persisted": True, "legs": legs}


@router.get("/feature-flags/overrides/{target_user_id}")
async def get_user_flag_overrides(target_user_id: str, user: TokenPayload = Depends(_require_superadmin)) -> dict:
    overrides = []
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.hgetall(f"feature_flags:user:{target_user_id}")
            for flag, val in raw.items():
                overrides.append(
                    {
                        "flag": flag.decode() if isinstance(flag, bytes) else flag,
                        "enabled": val in (b"1", "1", True),
                    }
                )
    except Exception as exc:
        logger.debug("user_flag_overrides: %s", exc)
    return {"overrides": overrides}


@router.patch("/feature-flags/overrides/{target_user_id}/{flag_name}")
async def set_user_flag_override(
    target_user_id: str,
    flag_name: str,
    body: SetUserFlagOverrideBody,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rc = sync_store()
    if rc is None:
        return store_unavailable("set_user_flag_override")
    try:
        if rc:
            rc.hset(f"feature_flags:user:{target_user_id}", flag_name, "1" if body.enabled else "0")
    except Exception as exc:
        logger.debug("set_user_flag_override: %s", exc)
    _log_superadmin_action(user, "set_user_flag_override", f"user={target_user_id} {flag_name}={body.enabled}")
    return {"ok": True}
