# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Admin API Router

Admin endpoints for system control and monitoring.
All endpoints require role >= 'admin'.
"""

from redis_url import redis_url_with_password

import asyncio
import json
import math
import logging
import os as _os
import re
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from api.auth import TokenPayload, require_role
from api.error_details import safe_error

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["Admin"])

app_state = None

# In-memory activity log (bounded at 50 entries, newest first)
activity_log: list = []
_ACTIVITY_MAX = 50

# Legacy JSON file path — kept for one-time migration on first startup
_RISK_SETTINGS_FILE = Path("config/risk_settings.json")

# Redis/DB config store key for risk settings
_RISK_SETTINGS_KEY = "risk_settings"

# Default risk settings — used when no persisted value exists
_RISK_SETTINGS_DEFAULTS: dict[str, Any] = {
    "max_risk_per_trade": 2.0,
    "max_open_positions": 5,
    "paper_trading_mode": True,
    "max_daily_loss": 5.0,
    "max_drawdown": 10.0,
}

# In-process cache — refreshed on every read from the shared store
_risk_settings: dict[str, Any] = dict(_RISK_SETTINGS_DEFAULTS)

# Admin-editable risk limits and their accepted ranges. Percent keys are whole
# numbers (2.0 means 2%), the unit the RiskManager constructor aliases use.
_RISK_LIMIT_RANGES: dict[str, tuple[type, float, float]] = {
    "max_risk_per_trade": (float, 0.0, 10.0),  # percent of equity per trade; 0 excluded
    "max_daily_loss": (float, 0.0, 50.0),  # percent; 0 excluded
    "max_drawdown": (float, 0.0, 50.0),  # percent; 0 excluded
    "max_open_positions": (int, 1, 100),
}


class RiskSettingError(ValueError):
    """A risk setting failed validation. The message names the key and the rule.

    ``args[0]`` is the caller-facing message; it is built here, never a raw
    exception, and ``status_code`` is the HTTP status for the refusal.
    """

    status_code = 422


class RiskSwitchToLiveError(RiskSettingError):
    """Paper -> live through a settings route is refused (a 400, not a 422)."""

    status_code = 400


def _validate_risk_values(values: dict[str, Any]) -> dict[str, Any]:
    """Return the risk keys in ``values`` with validated, typed values.

    Keys that are not risk settings are ignored here; callers decide whether
    unknown keys are an error. Raises RiskSettingError on a bad value.
    """
    clean: dict[str, Any] = {}
    for key, value in values.items():
        if key == "paper_trading_mode":
            if not isinstance(value, bool):
                raise RiskSettingError("paper_trading_mode must be true or false")
            clean[key] = value
            continue
        if key not in _RISK_LIMIT_RANGES:
            continue
        kind, low, high = _RISK_LIMIT_RANGES[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RiskSettingError(f"{key} must be a number")
        if kind is int:
            if not float(value).is_integer():
                raise RiskSettingError(f"{key} must be a whole number")
            number = int(value)
            if not low <= number <= high:
                raise RiskSettingError(f"{key} must be between {int(low)} and {int(high)}")
        else:
            number = float(value)  # type: ignore[assignment]
            if not (low < number <= high):
                raise RiskSettingError(f"{key} must be above {low:g} and at most {high:g}")
        clean[key] = number
    return clean


def _check_no_switch_to_live(current: dict[str, Any], new: dict[str, Any]) -> None:
    """Refuse paper -> live through this route. Going live is an approval-gated change."""
    if new.get("paper_trading_mode") is False and current.get("paper_trading_mode", True) is True:
        raise RiskSwitchToLiveError(
            "switching to live trading is not done through this route; it requires the approval path"
        )


def _push_risk_to_manager(config: Any, values: dict[str, Any]) -> None:
    """Write validated values to the fields the RiskManager enforces.

    The constructor converts percentages to fractions, but ``setattr`` after
    construction does not. Writing the alias alone reported success while the
    limit that is checked on every decision stayed unchanged, so the enforced
    ``*_pct`` fields are written here.
    """
    for key, value in values.items():
        if key == "max_risk_per_trade":
            config.max_position_size_pct = value / 100.0
        elif key == "max_daily_loss":
            config.max_daily_loss_pct = value / 100.0
            config.daily_loss_limit_pct = value / 100.0
        elif key == "max_drawdown":
            config.max_drawdown_pct = value / 100.0
        elif hasattr(config, key):
            setattr(config, key, value)


_start_time = time.time()


def set_state(state: Any) -> None:
    global app_state
    app_state = state


def log_activity(message: str) -> None:
    """Prepend entry to activity log, capped at _ACTIVITY_MAX."""
    activity_log.insert(0, {"time": time.time(), "message": message})
    while len(activity_log) > _ACTIVITY_MAX:
        activity_log.pop()
    logger.info("ADMIN: %s", message)


def _get_risk_settings() -> dict[str, Any]:
    """
    Read risk settings from the shared config store (Redis → DB → defaults).

    Always reads from the shared store so all pods see the same value.
    Updates the in-process cache as a side effect.
    """
    global _risk_settings
    try:
        from core.config_store import config_store

        stored = config_store.get(_RISK_SETTINGS_KEY)
        if stored:
            _risk_settings = {**_RISK_SETTINGS_DEFAULTS, **stored}
            return dict(_risk_settings)
    except Exception as exc:
        logger.warning("_get_risk_settings: config_store read failed: %s", exc)
    return dict(_risk_settings)


def _load_persisted_risk_settings() -> dict[str, Any]:
    """Read risk settings from the legacy JSON file (_RISK_SETTINGS_FILE).

    Returns an empty dict when the file is absent, unreadable, or contains
    invalid JSON.  Tests patch ``api.admin._RISK_SETTINGS_FILE`` to control
    which file is read.
    """
    try:
        if not _RISK_SETTINGS_FILE.exists():
            return {}
        return json.loads(_RISK_SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("_load_persisted_risk_settings: %s", exc)
        return {}


def _save_risk_settings(settings: dict[str, Any], changed_by: str = "system") -> bool:
    """Persist risk settings to the shared config store (Redis + DB).

    Falls back to writing the legacy JSON file when the config store is
    unavailable or returns False (e.g. in unit tests or offline environments).
    """
    try:
        from core.config_store import config_store

        ok = config_store.set(_RISK_SETTINGS_KEY, settings, changed_by=changed_by)
        if ok:
            return True
        # config_store returned False (e.g. DB unavailable) — fall through to file
        logger.warning("_save_risk_settings: config_store.set returned False, falling back to file")
    except Exception as exc:
        logger.warning(
            "_save_risk_settings: config_store unavailable (%s), falling back to file",
            exc,
        )

    try:
        _RISK_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Trailing newline: this path is repo-tracked (config/risk_settings.json),
        # so omitting it made every test run that exercised this fallback leave a
        # one-line diff on a committed risk-config file — noise a contributor
        # would have to notice and discard by hand, on a file that governs risk.
        _RISK_SETTINGS_FILE.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        return True
    except Exception as file_exc:
        logger.error("_save_risk_settings fallback failed: %s", file_exc)
        return False


def apply_persisted_risk_settings() -> None:
    """
    Load risk settings from the shared store and apply them at startup.

    Also migrates any legacy JSON file to the shared store on first run.
    Called once at startup by app.py after app_state is initialised.
    """

    # One-time migration: if the legacy JSON file exists and the shared store
    # has no value yet, migrate the file contents to the store.
    try:
        from core.config_store import config_store

        if _RISK_SETTINGS_FILE.exists() and config_store.get(_RISK_SETTINGS_KEY) is None:
            try:
                legacy = json.loads(_RISK_SETTINGS_FILE.read_text(encoding="utf-8"))
                if legacy:
                    config_store.set(_RISK_SETTINGS_KEY, legacy, changed_by="migration")
                    logger.info(
                        "apply_persisted_risk_settings: migrated %d keys from %s to config_store",
                        len(legacy),
                        _RISK_SETTINGS_FILE,
                    )
            except Exception as mig_exc:
                logger.warning("Risk settings migration failed (non-fatal): %s", mig_exc)
    except Exception as exc:
        logger.debug(
            "apply_persisted_risk_settings: config_store unavailable, skipping migration: %s",
            exc,
        )


def _push_risk_settings_to_manager(persisted: dict) -> None:
    """Apply persisted settings to the live RiskManager if initialised."""
    try:
        if app_state is not None:
            rm = getattr(app_state, "risk_manager", None)
            if rm is not None:
                for key, value in persisted.items():
                    if hasattr(rm, key):
                        setattr(rm, key, value)
                        logger.debug("apply_persisted_risk_settings: set risk_manager.%s = %s", key, value)
    except Exception as exc:
        logger.warning("apply_persisted_risk_settings: RiskManager update failed: %s", exc)


class AdminStatusResponse(BaseModel):
    components: dict[str, bool]


class SimpleStatusResponse(BaseModel):
    status: str


class RiskSettingsResponse(BaseModel):
    status: str
    settings: dict[str, Any]


@router.get(
    "/status",
    response_model=AdminStatusResponse,
    summary="Full system component status",
)
async def admin_status(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Full system status. Requires: role >= 'admin'."""
    if not app_state:
        raise HTTPException(status_code=503, detail="App not initialized")

    components: dict[str, bool] = {
        "config": app_state.config is not None,
        "database": app_state.db_engine is not None,
        "cache": app_state.cache is not None,
    }

    # Broker
    try:
        broker = getattr(app_state, "broker", None)
        components["broker"] = broker is not None
    except Exception:
        components["broker"] = False

    # Risk manager
    try:
        rm = getattr(app_state, "risk_manager", None)
        components["risk_manager"] = rm is not None
    except Exception:
        components["risk_manager"] = False

    # Brain / strategy brain
    try:
        brain = getattr(app_state, "strategy_brain", None) or getattr(app_state, "brain", None)
        components["brain"] = brain is not None
    except Exception:
        components["brain"] = False

    # Signal engine
    try:
        from core.signal_engine import get_signal_engine_status

        se_status = get_signal_engine_status()
        components["signal_engine"] = se_status.get("ml_available", False)
    except Exception:
        components["signal_engine"] = False

    # Hourly trainer
    try:
        ht = getattr(app_state, "hourly_trainer", None)
        components["hourly_trainer"] = ht is not None
    except Exception:
        components["hourly_trainer"] = False

    # Online learner (Phase 3)
    try:
        from research.pipeline.online_learning import list_online_learners

        learners = list_online_learners()
        components["online_learner"] = len(learners) > 0
    except Exception:
        components["online_learner"] = False

    # Data feed — NuclearStreamer (primary) or RealTimePriceEngine (fallback)
    try:
        nuclear = getattr(app_state, "nuclear_streamer", None)
        if nuclear is not None:
            components["data_feed"] = nuclear.status().get("is_running", False)
        else:
            df_engine = getattr(app_state, "price_engine", None) or getattr(app_state, "data_engine", None)
            components["data_feed"] = df_engine is not None and (
                getattr(df_engine, "active", False) or getattr(df_engine, "is_running", False)
            )
    except Exception:
        components["data_feed"] = False

    return {"components": components}


@router.get("/logs")
async def get_logs(
    limit: int = 100,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Recent activity log. Requires: role >= 'admin'."""
    return activity_log[-limit:]


@router.post(
    "/pause",
    response_model=SimpleStatusResponse,
    summary="Pause all automated trading",
)
async def pause_trading(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Pause all automated trading by activating the kill switch. Requires: role >= 'admin'.

    Previously targeted app_state.brain, which is never set in the live startup
    sequence (the registered component is `strategy_brain`, a different object) —
    so this endpoint returned 503 unconditionally. It now uses the real kill
    switch, which every trading pipeline respects (via the shared flag file/Redis).
    """
    try:
        from kill_switch import get_kill_switch

        get_kill_switch().activate(reason=f"Admin pause by {user.sub}")
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("pause_trading: kill switch activate failed: %s", exc)
        raise HTTPException(status_code=503, detail="Trading pause unavailable") from exc
    log_activity(f"Trading paused by {user.sub}")
    return {"status": "paused"}


@router.post(
    "/resume",
    response_model=SimpleStatusResponse,
    summary="Resume automated trading",
)
async def resume_trading(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Resume automated trading by deactivating the kill switch. Requires: role >= 'admin'.

    Deactivation requires HOPEFX_KILL_SWITCH_TOKEN to be configured (the kill
    switch refuses to resume without it, by design).
    """
    try:
        import os

        from kill_switch import get_kill_switch

        get_kill_switch().deactivate(token=os.environ.get("HOPEFX_KILL_SWITCH_TOKEN"))
    except Exception as exc:
        logger.error("resume_trading: kill switch deactivate failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Trading resume failed — verify HOPEFX_KILL_SWITCH_TOKEN is set.",
        ) from exc
    log_activity(f"Trading resumed by {user.sub}")
    return {"status": "resumed"}


@router.post(
    "/risk-settings",
    response_model=RiskSettingsResponse,
    summary="Update live risk management parameters",
)
async def update_risk_settings(
    settings: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Update risk settings in the shared config store and push to the live
    RiskManager on this pod.  Other pods pick up the change on their next
    read from the shared store.
    Requires: role >= 'admin'.
    """
    if not app_state or not app_state.risk_manager:
        raise HTTPException(status_code=503, detail="Risk manager not available")

    unknown = sorted(k for k in settings if k not in _RISK_LIMIT_RANGES and k != "paper_trading_mode")
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown risk setting(s): {', '.join(unknown)}")
    try:
        clean = _validate_risk_values(settings)
        current = _get_risk_settings()
        _check_no_switch_to_live(current, clean)
    except RiskSettingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    # Merge with current settings and persist; a refused write is not a success.
    current.update(clean)
    if not _save_risk_settings(current, changed_by=user.sub):
        raise HTTPException(status_code=503, detail="Config store write failed; nothing was applied")
    _risk_settings.update(current)

    # Apply to the enforced fields on this pod
    _push_risk_to_manager(app_state.risk_manager.config, clean)

    log_activity(f"Risk settings updated by {user.sub}: {list(clean.keys())}")
    return {"status": "success", "settings": clean}


# ── KYC management ────────────────────────────────────────────────────────────


class KYCDecision(BaseModel):
    user_id: str
    action: str  # "approve" | "reject" | "request_more_info"
    notes: str | None = None


@router.get("/kyc/pending")
async def list_pending_kyc(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """List users with pending KYC submissions. Requires: role >= 'admin'."""
    try:
        from core.app_state import app_state as _state
        from database.user_models import User

        if not _state or not _state.db_session_factory:
            raise HTTPException(status_code=503, detail="Database not available")

        def _query() -> Any:
            with _state.db_session_factory() as session:  # type: ignore[misc]  # pylint: disable=not-callable
                rows = session.query(User).filter(User.kyc_status.in_(["pending", "submitted", "under_review"])).all()
                return [
                    {
                        "user_id": u.id,
                        "email": u.email,
                        "username": u.username,
                        "kyc_status": u.kyc_status,
                        "created_at": str(u.created_at),
                    }
                    for u in rows
                ]

        import asyncio as _aio

        users = await _aio.to_thread(_query)
        return {"count": len(users), "users": users}
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("admin endpoint error: %s", exc)
        raise HTTPException(status_code=500, detail="Operation failed — check server logs") from None


@router.post("/kyc/decide")
async def decide_kyc(
    body: KYCDecision,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Approve, reject, or request more info for a KYC submission.

    action: 'approve' | 'reject' | 'request_more_info'
    Requires: role >= 'admin'.
    """
    if body.action not in ("approve", "reject", "request_more_info"):
        raise HTTPException(
            status_code=400,
            detail="action must be approve | reject | request_more_info",
        )

    try:
        from core.app_state import app_state as _state
        from database.user_models import User

        if not _state or not _state.db_session_factory:
            raise HTTPException(status_code=503, detail="Database not available")

        import asyncio as _aio

        status_map = {
            "approve": "approved",
            "reject": "rejected",
            "request_more_info": "more_info_required",
        }

        def _update_kyc() -> Any:
            with _state.db_session_factory() as session:  # type: ignore[misc]  # pylint: disable=not-callable
                t = session.query(User).filter_by(id=body.user_id).first()
                if not t:
                    return None
                t.kyc_status = status_map[body.action]
                session.commit()
                return True

        found = await _aio.to_thread(_update_kyc)
        if found is None:
            raise HTTPException(status_code=404, detail="User not found")

        # Audit log
        log_activity(
            f"KYC {body.action} for user {body.user_id} by admin {user.sub}"
            + (f" — {body.notes}" if body.notes else ""),
        )

        # Notify user via email
        try:
            from core.email_service import _send
            from database.user_models import User as _User

            def _fetch_email() -> Any:
                with _state.db_session_factory() as session:  # type: ignore[misc]  # pylint: disable=not-callable
                    return session.query(_User).filter_by(id=body.user_id).first()

            target = await _aio.to_thread(_fetch_email)
            if target:
                subject_map = {
                    "approve": "Your KYC has been approved",
                    "reject": "Your KYC submission was not approved",
                    "request_more_info": "Additional information required for KYC",
                }
                msg_map = {
                    "approve": "Your identity verification has been approved. You can now trade without restrictions.",
                    "reject": f"Your KYC submission was not approved. {body.notes or ''}",
                    "request_more_info": f"We need additional information to complete your verification. {body.notes or ''}",
                }
                _send(
                    to=target.email,
                    subject=subject_map[body.action],
                    html=f"<p>{msg_map[body.action]}</p>",
                    text=msg_map[body.action],
                )
        except Exception as email_exc:
            logger.warning("KYC notification email failed (non-fatal): %s", email_exc)

        return {
            "status": "success",
            "user_id": body.user_id,
            "kyc_status": status_map[body.action],
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("admin endpoint error: %s", exc)
        raise HTTPException(status_code=500, detail="Operation failed — check server logs") from None


@router.get("/kyc/{user_id}")
async def get_kyc_status(
    user_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Get KYC status for a specific user. Requires: role >= 'admin'."""
    try:
        from core.app_state import app_state as _state
        from database.user_models import User

        if not _state or not _state.db_session_factory:
            raise HTTPException(status_code=503, detail="Database not available")

        import asyncio as _aio

        def _fetch() -> Any:
            with _state.db_session_factory() as session:  # type: ignore[misc]  # pylint: disable=not-callable
                t = session.query(User).filter_by(id=user_id).first()
                if not t:
                    return None
                return {
                    "user_id": t.id,
                    "email": t.email,
                    "kyc_status": t.kyc_status,
                    "is_email_verified": t.is_email_verified,
                    "role": t.role,
                    "status": t.status,
                }

        result = await _aio.to_thread(_fetch)
        if result is None:
            raise HTTPException(status_code=404, detail="User not found")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("admin endpoint error: %s", exc)
        raise HTTPException(status_code=500, detail="Operation failed — check server logs") from None


# ── New endpoints expected by tests ──────────────────────────────────────────


@router.get("/system-info", response_model=None, summary="Server version and uptime")
def get_system_info(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Server version and uptime. Requires: role >= 'admin'."""
    return {
        "version": "1.0.0",
        "status": "running",
        "uptime": time.time() - _start_time,
    }


@router.get("/settings")
@router.get("/settings-data")
def get_settings(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Read current risk settings from the shared config store.

    Always reads from Redis/DB so the response reflects the latest value
    regardless of which pod last wrote it.
    Requires: role >= 'admin'.
    """
    return _get_risk_settings()


@router.post("/settings")
@router.post("/settings-data")
def save_settings(
    payload: dict[str, Any],
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Update risk settings in the shared config store (Redis + DB).

    Changes are immediately visible to all pods.
    Requires: role >= 'admin'.
    """
    # The form posts the whole settings object; non-risk keys are stored as before.
    # Risk keys present in the payload are validated, and a bad value is a 422.
    try:
        clean = _validate_risk_values(payload)
        current = _get_risk_settings()
        _check_no_switch_to_live(current, clean)
    except RiskSettingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc
    try:
        current.update(payload)
        ok = _save_risk_settings(current, changed_by=user.sub)
    except Exception as exc:
        logger.exception("save_settings failed")
        raise HTTPException(status_code=500, detail="Settings save failed — check server logs") from exc
    if not ok:
        raise HTTPException(status_code=503, detail="Config store write failed; nothing was applied")
    # Update local cache
    _risk_settings.update(current)
    # Push the validated risk limits to the RiskManager on this pod
    try:
        rm = getattr(app_state, "risk_manager", None) if app_state is not None else None
        if rm is not None and clean:
            _push_risk_to_manager(rm.config, clean)
    except Exception as rm_exc:
        logger.warning("save_settings: RiskManager update failed: %s", rm_exc)
    log_activity(f"Settings updated by {user.sub}: {list(payload.keys())}")
    return {"status": "ok", "saved": list(payload.keys())}


@router.get("/activity")
def get_activity(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """All user activity logs. Requires: role >= 'admin'."""
    entries = [
        {
            "action": e.get("message", "").lower().replace(" ", "_")[:30],
            "message": e.get("message", ""),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(e.get("time", 0))),
        }
        for e in activity_log
    ]
    return {"events": entries, "count": len(entries)}


def _dashboard_broker_stats(trading_stats: dict, module_status: dict) -> None:
    """Populate broker-related fields in-place."""
    try:
        if app_state is not None:
            broker = getattr(app_state, "broker", None)
            if broker is not None:
                module_status["brokers"] = True
                pos = getattr(broker, "_cached_positions", None)
                if pos is not None:
                    trading_stats["open_positions"] = len(pos)
    except Exception as exc:
        logger.debug("dashboard-data broker stats failed: %s", exc)


def _dashboard_risk_stats(trading_stats: dict) -> dict:
    """Return risk_status dict and update trading_stats daily_pnl."""
    risk_status: dict[str, Any] = {"within_limits": True}
    try:
        if app_state is not None:
            rm = getattr(app_state, "risk_manager", None)
            if rm is not None:
                rm_status = rm.get_status() if hasattr(rm, "get_status") else {}
                risk_status = {
                    "within_limits": not rm_status.get("trading_halted", False),
                    "trading_halted": rm_status.get("trading_halted", False),
                    "halt_reason": rm_status.get("halt_reason"),
                    "daily_pnl": rm_status.get("daily_pnl", 0.0),
                    "drawdown_pct": rm_status.get("drawdown_pct", 0.0),
                    "kill_switch": rm_status.get("kill_switch_active", False),
                }
                trading_stats["daily_pnl"] = rm_status.get("daily_pnl", 0.0)
    except Exception as exc:
        logger.debug("dashboard-data risk stats failed: %s", exc)
    return risk_status


def _dashboard_trade_stats(trading_stats: dict) -> None:
    """Populate total_trades and paper_fill_count in-place."""
    try:
        from monitoring.trade_logger import get_trade_logger

        tl = get_trade_logger()
        tl_stats = tl.get_stats() if hasattr(tl, "get_stats") else {}
        trading_stats["total_trades"] = tl_stats.get("total_fills", 0)
    except Exception as exc:
        logger.warning("dashboard-data trade logger stats failed: %s", exc)

    try:
        from research.pipeline.paper_trading_gate import get_gate

        trading_stats["paper_fill_count"] = get_gate().fill_count
    except Exception as exc:
        logger.debug("dashboard-data paper trading gate stats failed: %s", exc)


def _dashboard_signal_status(module_status: dict) -> None:
    """Populate signal_engine and strategies flags in-place."""
    try:
        from core.signal_engine import get_signal_engine_status

        se = get_signal_engine_status()
        module_status["signal_engine"] = se.get("ml_available", False)
        module_status["strategies"] = True
    except Exception as exc:
        logger.debug("dashboard-data signal engine status failed: %s", exc)


@router.get("/dashboard-data")
def get_dashboard_data(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Full system state. Requires: role >= 'admin'."""

    trading_stats: dict[str, Any] = {
        "total_trades": 0,
        "open_positions": 0,
        "daily_pnl": 0.0,
        "total_strategies": 0,
        "active_strategies": 0,
        "total_pnl": 0.0,
        "win_rate": 0.0,
        "active_orders": 0,
        "total_signals": 0,
    }
    module_status: dict[str, Any] = {
        "strategies": False,
        "brokers": False,
        "signal_engine": False,
        "config": True,
        "database": False,
        "cache": False,
        "risk": False,
        "ml": False,
        "analytics": False,
        "monetization": False,
        "notifications": False,
        "backtesting": True,
    }

    _dashboard_broker_stats(trading_stats, module_status)
    risk_status = _dashboard_risk_stats(trading_stats)
    _dashboard_trade_stats(trading_stats)
    _dashboard_signal_status(module_status)

    # Enrich module status from app_state
    if app_state is not None:
        module_status["database"] = getattr(app_state, "db_engine", None) is not None
        module_status["cache"] = getattr(app_state, "cache", None) is not None
        module_status["risk"] = getattr(app_state, "risk_manager", None) is not None

    # Enrich trading stats from strategies
    try:
        if app_state is not None:
            strategies = getattr(app_state, "strategies", None) or {}
            if isinstance(strategies, dict):
                trading_stats["total_strategies"] = len(strategies)
                trading_stats["active_strategies"] = sum(
                    1
                    for s in strategies.values()
                    if getattr(s, "status", "").upper() == "RUNNING" or getattr(s, "is_running", False)
                )
    except Exception as exc:
        logger.debug("dashboard-data strategy count failed: %s", exc)

    # Enrich risk_status with fields expected by the template
    current_settings = _get_risk_settings()
    risk_status.setdefault("current_drawdown", risk_status.get("drawdown_pct", 0.0))
    risk_status.setdefault("max_drawdown_limit", current_settings.get("max_drawdown", 10.0))
    risk_status.setdefault("risk_utilization", 0.0)
    risk_status.setdefault("daily_loss_pct", abs(risk_status.get("daily_pnl", 0.0)))
    risk_status.setdefault("max_daily_loss", current_settings.get("max_daily_loss", 5.0))
    risk_status.setdefault("open_positions", trading_stats.get("open_positions", 0))
    risk_status.setdefault("max_positions", current_settings.get("max_open_positions", 5))
    risk_status.setdefault("current_balance", 0.0)
    try:
        if app_state is not None:
            rm = getattr(app_state, "risk_manager", None)
            if rm is not None:
                rm_status = rm.get_status() if hasattr(rm, "get_status") else {}
                risk_status["current_balance"] = rm_status.get("balance", 0.0)
                max_dd = current_settings.get("max_drawdown", 10.0)
                if max_dd > 0:
                    risk_status["risk_utilization"] = round(risk_status["current_drawdown"] / max_dd * 100, 1)
    except Exception as exc:
        logger.debug("dashboard-data risk_status enrichment failed: %s", exc)

    # Market data section
    market_data: dict[str, Any] = {
        "data_feed": "Yahoo Finance",
        "cached_symbols": 0,
        "last_update": "—",
        "status": "operational",
    }
    try:
        if app_state is not None:
            cache = getattr(app_state, "cache", None)
            if cache is not None:
                market_data["cached_symbols"] = getattr(cache, "symbol_count", 0) or len(getattr(cache, "_cache", {}))
                market_data["last_update"] = str(getattr(cache, "last_update", "—"))
            nuclear = getattr(app_state, "nuclear_streamer", None)
            if nuclear is not None:
                ns_status = nuclear.status() if hasattr(nuclear, "status") else {}
                market_data["data_feed"] = "Nuclear Streamer"
                market_data["status"] = "operational" if ns_status.get("is_running") else "degraded"
    except Exception as exc:
        logger.debug("dashboard-data market_data failed: %s", exc)

    # Recent activity for the template
    recent = [
        {"message": e["message"], "timestamp": time.strftime("%H:%M:%S", time.localtime(e["time"]))}
        for e in activity_log[:10]
    ]

    # System health with all fields the template reads
    uptime_secs = time.time() - _start_time
    hours, rem = divmod(int(uptime_secs), 3600)
    mins, secs = divmod(rem, 60)
    uptime_str = f"{hours}h {mins}m {secs}s"

    system_health = {
        "status": "running",
        "version": "1.0.0",
        "environment": _os.getenv("APP_ENV", _os.getenv("ENVIRONMENT", "production")),
        "uptime": uptime_str,
        "uptime_seconds": uptime_secs,
        "pid": _os.getpid(),
    }

    return {
        "system_health": system_health,
        "trading_stats": trading_stats,
        "risk_status": risk_status,
        "module_status": module_status,
        "market_data": market_data,
        "recent_activity": recent,
    }


@router.get("/system-metrics", response_model=None, summary="System resource metrics")
def get_system_metrics(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Prometheus-style system metrics. Requires: role >= 'admin'."""

    uptime_secs = time.time() - _start_time
    memory_mb: float = 0.0
    cpu_pct: float = 0.0

    try:
        import psutil

        proc = psutil.Process(_os.getpid())
        memory_mb = round(proc.memory_info().rss / 1_048_576, 2)
        cpu_pct = round(proc.cpu_percent(interval=0.1), 2)
    except Exception as exc:
        logger.debug("system-metrics psutil failed: %s", exc)

    return {
        "uptime": uptime_secs,
        "uptime_seconds": uptime_secs,
        "memory_mb": memory_mb,
        "cpu_pct": cpu_pct,
        "pid": _os.getpid(),
    }


@router.get("/redteam/observability", response_model=None, summary="Red Team operational observability")
def get_redteam_observability(user: TokenPayload = Depends(require_role("superadmin"))) -> Any:
    """Red Team operational status: metrics, acceptance gates, kill switch,
    adapter health, and open findings — all from live Red Team modules.

    Superadmin-gated: the Red Team surface requires superadmin rank.
    """
    try:
        from ai.redteam.metrics import SecurityMetricsEngine
        from ai.redteam.acceptance_gates import AcceptanceGateVerifier
        from ai.redteam.policy import RedTeamPolicyGateway
        from ai.redteam.capabilities import build_red_team_registry
        from ai.redteam.campaign import RedTeamCampaign
    except ImportError:
        return {"available": False, "error": "Red Team modules not available"}

    # Metrics summary
    metrics_report = SecurityMetricsEngine().generate_report()
    metrics_summary = {
        "total_metrics": len(metrics_report.metrics),
        "report_id": metrics_report.report_id,
        "generated_at": metrics_report.generated_at,
    }

    # Acceptance gate summary
    gate_report = AcceptanceGateVerifier().verify()
    gate_summary = {
        "all_passed": gate_report.all_passed,
        "total_checks": gate_report.total_checks,
        "passed_gates": len(gate_report.passed_gates),
        "failed_gates": len(gate_report.failed_gates),
        "critical_failures": gate_report.total_critical_failures,
        "gates_total": len(gate_report.verdicts),
    }

    # Policy gateway / kill switch status
    gateway = RedTeamPolicyGateway()
    gateway_status = {
        "kill_switch_active": gateway.kill_switch_active,
        "scopes": gateway.scopes(),
    }

    # Adapter health
    registry = build_red_team_registry()
    adapter_health = {
        "total_adapters": len(registry),
        "healthy": 0,
        "degraded": 0,
        "unhealthy": 0,
    }
    for adapter in registry.values():
        try:
            # Lightweight health check — verify spec is intact
            if adapter.spec is not None and adapter.spec.capabilities:
                adapter_health["healthy"] += 1
            else:
                adapter_health["degraded"] += 1
        except Exception:
            adapter_health["unhealthy"] += 1

    # Open findings
    try:
        campaign = RedTeamCampaign()
        findings = campaign.all_findings()
        open_findings = sum(1 for f in findings if f.status in ("open", "investigating", "triaged"))
        findings_summary = {
            "total_findings": len(findings),
            "open_findings": open_findings,
            "closed_findings": sum(1 for f in findings if f.status == "closed"),
        }
    except Exception as exc:
        # Not read is not zero: a clean record here would hide open findings.
        logger.warning("redteam observability: findings not readable: %s", type(exc).__name__)
        findings_summary = {
            "total_findings": None,
            "open_findings": None,
            "closed_findings": None,
            "reason": f"red-team findings not readable ({type(exc).__name__})",
        }

    return {
        "available": True,
        "metrics": metrics_summary,
        "acceptance_gates": gate_summary,
        "policy_gateway": gateway_status,
        "adapter_health": adapter_health,
        "findings": findings_summary,
        "overall_status": "healthy"
        if (
            gate_summary["all_passed"]
            and not gateway_status["kill_switch_active"]
            and findings_summary["open_findings"] is not None
        )
        else "degraded",
    }


# ── Aliases expected by tests ─────────────────────────────────────────────────
_activity_log = activity_log


def _check_module(name: str) -> bool:
    """Return True if a module can be imported."""
    import importlib.util

    return importlib.util.find_spec(name) is not None


# ── Admin HTML pages ──────────────────────────────────────────────────────────

_TEMPLATES_DIR = Path(__file__).parent.parent / "templates"


def _serve_admin_template(name: str, title: str) -> HTMLResponse:
    """Render an admin template file, substituting the page title."""
    path = _TEMPLATES_DIR / "admin" / name
    if path.exists():
        content = path.read_text(encoding="utf-8")
        # Inject title into the Jinja2 block so it renders without a template engine
        content = content.replace("{% block title %}", "").replace("{% endblock %}", "", 1)
        # Wrap blocks: extend base inline
        base_path = _TEMPLATES_DIR / "base.html"
        if base_path.exists():
            base = base_path.read_text(encoding="utf-8")
            # Replace Jinja extends/block tags with plain HTML
            base = re.sub(r"\{%[-\s]*extends[^%]*%\}", "", base)
            base = re.sub(r"\{%[-\s]*block title[-\s]*%\}.*?\{%[-\s]*endblock[-\s]*%\}", title, base, flags=re.DOTALL)
            block_match = re.search(
                r"\{%[-\s]*block content[-\s]*%\}.*?\{%[-\s]*endblock[-\s]*%\}", content, flags=re.DOTALL
            )
            block_body = ""
            if block_match:
                block_body = re.sub(r"\{%[-\s]*block content[-\s]*%\}", "", block_match.group())
                block_body = re.sub(r"\{%[-\s]*endblock[-\s]*%\}", "", block_body)
            # Replace {{ title }} in base
            base = base.replace("{{ title }}", title)
            full = base.replace("{% block content %}{% endblock %}", block_body)
            full = re.sub(r"\{%[^%]*%\}", "", full)  # strip any remaining Jinja tags
            return HTMLResponse(content=full)
    # Fallback: minimal page
    return HTMLResponse(
        content=f"""<!DOCTYPE html>
<html><head><title>HOPEFX Admin — {title}</title>
<meta charset="UTF-8">
<style>body{{font-family:sans-serif;padding:40px;background:#f5f7fa;color:#2c3e50}}</style>
</head>
<body><h1>HOPEFX Admin — {title}</h1>
<p style="color:#e74c3c;">Template not found: templates/admin/{name}</p>
<a href="/api/admin/">← Back to Dashboard</a>
</body></html>"""
    )


@router.get("/", response_class=HTMLResponse)
def admin_dashboard(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Admin dashboard. Requires: role >= 'admin'."""
    return _serve_admin_template("dashboard.html", "Dashboard")


@router.get("/strategies", response_class=HTMLResponse)
def admin_strategies(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Strategy management page. Requires: role >= 'admin'."""
    return _serve_admin_template("strategies.html", "Strategies")


@router.get("/settings-page", response_class=HTMLResponse)
def admin_settings_page(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Settings HTML page. Requires: role >= 'admin'."""
    return _serve_admin_template("settings.html", "Settings")


@router.get("/monitoring", response_class=HTMLResponse)
def admin_monitoring(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Monitoring page. Requires: role >= 'admin'."""
    return _serve_admin_template("monitoring.html", "Monitoring")


# ── Missing endpoints required by AdminPanel.tsx ──────────────────────────────


@router.get("/overview", summary="Admin overview KPIs")
def get_admin_overview(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Return platform-wide KPIs for the admin landing dashboard.

    A figure that was not measured is ``None``, named in ``unmeasured`` and
    explained in ``unmeasured_reasons``. Every KPI used to start at 0 and keep it
    when its source was missing or raised, so a broken source read as "zero"; a
    measured zero (a running engine with no fills today) is still 0.
    """
    reasons: dict[str, str] = {}

    def _unmeasured(fields: tuple[str, ...], why: str) -> None:
        for f in fields:
            reasons[f] = why

    total_users: int | None = None
    active_users_24h: int | None = None
    active_subscriptions: int | None = None
    total_trades_today: int | None = None
    open_positions: int | None = None
    revenue_today_usd: float | None = None
    revenue_mtd_usd: float | None = None

    # Users come from the SQL user table: the record login checks. The previous
    # source was the subscription manager, which counts subscriptions, not users.
    try:
        from datetime import datetime as _dtu
        from datetime import timedelta as _tdu

        from database.connection import SessionLocal
        from database.user_models import User

        db = SessionLocal()
        try:
            total_users = db.query(User).count()
            # last_login_at is stored as naive UTC.
            cutoff = _dtu.now(_tz_utc()).replace(tzinfo=None) - _tdu(hours=24)
            active_users_24h = db.query(User).filter(User.last_login_at >= cutoff).count()
        finally:
            db.close()
    except Exception as exc:
        logger.warning("admin overview users: %s", exc)
        total_users = active_users_24h = None
        _unmeasured(("total_users", "active_users_24h"), f"user table not readable ({type(exc).__name__})")
    try:
        from monetization.subscription import subscription_manager

        if not hasattr(subscription_manager, "get_all_subscriptions"):
            _unmeasured(("active_subscriptions",), "the subscription manager cannot list subscriptions")
        else:
            subs = subscription_manager.get_all_subscriptions()
            active_subscriptions = sum(1 for s in subs if getattr(s, "status", "") in ("active", "trialing"))
    except Exception as exc:
        logger.warning("admin overview subscriptions: %s", exc)
        _unmeasured(("active_subscriptions",), f"subscriptions not readable ({type(exc).__name__})")

    # Trading stats from the shared engine. No engine is "not measured", not zero:
    # personal paper accounts trade without it (CLAUDE.md, ENGINE_AUTOSTART).
    try:
        from core.app_state import app_state as _as

        engine = getattr(_as, "hopefx_engine", None)
        if engine is None:
            _unmeasured(("total_trades_today", "open_positions"), "the shared trading engine is not running")
        else:
            fills = list(getattr(engine, "_fill_history", []))
            open_pos = dict(getattr(engine, "_open_positions", {}))
            from datetime import datetime as _dt2, timezone as _tz2

            today = _dt2.now(_tz2.utc).date()
            total_trades_today = sum(
                1
                for f in fills
                if getattr(f, "filled_at", None) and hasattr(f.filled_at, "date") and f.filled_at.date() == today
            )
            open_positions = len(open_pos)
    except Exception as exc:
        logger.warning("admin overview engine: %s", exc)
        total_trades_today = open_positions = None
        _unmeasured(("total_trades_today", "open_positions"), f"engine not readable ({type(exc).__name__})")

    # Revenue from analytics
    try:
        from monetization.analytics import revenue_analytics
        from datetime import datetime as _dt3, timezone as _tz3

        now = _dt3.now(_tz3.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        mtd_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        rev_today = revenue_analytics.get_revenue_by_period(today_start, now)  # type: ignore[arg-type]
        rev_mtd = revenue_analytics.get_revenue_by_period(mtd_start, now)  # type: ignore[arg-type]
        revenue_today_usd = float(sum(rev_today.values())) if isinstance(rev_today, dict) else float(rev_today or 0)  # type: ignore[arg-type]
        revenue_mtd_usd = float(sum(rev_mtd.values())) if isinstance(rev_mtd, dict) else float(rev_mtd or 0)  # type: ignore[arg-type]
    except Exception as exc:
        logger.warning("admin overview revenue: %s", exc)
        revenue_today_usd = revenue_mtd_usd = None
        _unmeasured(("revenue_today_usd", "revenue_mtd_usd"), f"revenue analytics not readable ({type(exc).__name__})")

    # ML accuracy. This read SignalFilter().get_stats()["accuracy"] with a 0.0
    # default; the real get_stats() has no such key and the filter is constructed
    # empty here, so the admin page showed "0.0%" on every call. Only a finite
    # value the filter actually reports counts.
    ml_model_accuracy: float | None = None
    try:
        from ml.signal_filter import SignalFilter

        sf = SignalFilter()
        stats = sf.get_stats() if hasattr(sf, "get_stats") else {}
        raw = stats.get("accuracy") if isinstance(stats, dict) else None
        if isinstance(raw, int | float) and math.isfinite(raw):
            ml_model_accuracy = float(raw)
        else:
            _unmeasured(("ml_model_accuracy",), "the signal filter reports no evaluated accuracy")
    except Exception as exc:
        logger.warning("admin overview ml: %s", exc)
        _unmeasured(("ml_model_accuracy",), f"the signal filter is not readable ({type(exc).__name__})")
    _unmeasured(("flagged_accounts",), "no account-flagging source is wired to this endpoint")
    _unmeasured(("pending_withdrawals",), "no withdrawal queue is read by this endpoint")
    _unmeasured(("ws_connections",), "the WebSocket connection count is not read by this endpoint")
    # Uptime: no availability probe exists. The old value was uptime/uptime,
    # always 99.99 by construction.
    _unmeasured(("platform_uptime_pct",), "no availability probe exists")

    return {
        "total_users": total_users,
        "active_users_24h": active_users_24h,
        "total_trades_today": total_trades_today,
        "open_positions": open_positions,
        "revenue_today_usd": round(revenue_today_usd, 2) if revenue_today_usd is not None else None,
        "revenue_mtd_usd": round(revenue_mtd_usd, 2) if revenue_mtd_usd is not None else None,
        "platform_uptime_pct": None,
        "active_subscriptions": active_subscriptions,
        "pending_withdrawals": None,
        "flagged_accounts": None,
        "ml_model_accuracy": round(ml_model_accuracy, 4) if ml_model_accuracy is not None else None,
        "ws_connections": None,
        "unmeasured": sorted(reasons),
        "unmeasured_reasons": reasons,
    }


@router.get("/alerts", summary="Active admin alerts")
@router.get("/status", summary="Active admin alerts (alias for /alerts used by frontend adminApi)")
def get_admin_alerts(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Return active system alerts for the admin dashboard."""
    alerts = []

    # Check kill switch
    try:
        from kill_switch import get_kill_switch

        ks = get_kill_switch()
        if ks.is_active():
            alerts.append(
                {
                    "id": "kill-switch-active",
                    "severity": "critical",
                    "title": "Kill Switch Active",
                    "message": "All trading has been halted by the kill switch.",
                    "created_at": _import_datetime().now(_import_utc()).isoformat(),
                    "resolved": False,
                }
            )
    except Exception:  # nosec B110  # noqa: S110
        pass

    # Check engine health
    try:
        from core.app_state import app_state as _as2

        engine = getattr(_as2, "hopefx_engine", None)
        if engine is None:
            alerts.append(
                {
                    "id": "engine-offline",
                    "severity": "warning",
                    "title": "Trading Engine Offline",
                    "message": "The trading engine is not initialised. Paper trading mode may be active.",
                    "created_at": _import_datetime().now(_import_utc()).isoformat(),
                    "resolved": False,
                }
            )
    except Exception:  # nosec B110  # noqa: S110
        pass

    # Check DB
    try:
        from api.db_store import db_get

        db_get("health_check")
    except Exception:
        alerts.append(
            {
                "id": "db-unavailable",
                "severity": "warning",
                "title": "Database Unavailable",
                "message": "Config store is using in-memory fallback. Data will not persist across restarts.",
                "created_at": _import_datetime().now(_import_utc()).isoformat(),
                "resolved": False,
            }
        )

    return {"alerts": alerts, "total": len(alerts)}


def _import_datetime() -> Any:
    from datetime import datetime

    return datetime


def _import_utc() -> Any:
    from datetime import timezone

    return timezone.utc


@router.get("/audit-log/export", summary="Export audit log as CSV")
def export_audit_log(
    limit: int = 1000,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Export the audit log as a CSV file."""
    import csv
    import io

    from fastapi.responses import StreamingResponse

    from database.connection import SessionLocal
    from database.models import AuditLogEntry

    # Same source as GET /audit-log: the hash-chained AuditLogEntry table. The
    # export previously read the ``audit_event:`` db_store prefix, which nothing
    # writes, so every export was a header-only file.
    limit = min(max(1, limit), 10000)
    db = SessionLocal()
    try:
        rows = db.query(AuditLogEntry).order_by(AuditLogEntry.created_at.desc()).limit(limit).all()
        events = [_normalise_audit_row(r) for r in rows]
    finally:
        db.close()

    output = io.StringIO()
    fieldnames = ["event_id", "user_id", "event_type", "detail", "ip_address", "created_at"]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for ev in events:
        writer.writerow(
            {
                "event_id": ev.get("id"),
                "user_id": ev.get("user_id"),
                "event_type": ev.get("event_type"),
                "detail": ev.get("detail"),
                "ip_address": ev.get("ip_address"),
                "created_at": ev.get("timestamp"),
            }
        )
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_log.csv"},
    )


# ── User management endpoints ───────────────────────────────────
#
# These read and write the SQL ``User`` row, the same record login checks
# (``auth/service.py`` refuses any status other than ``active``). They previously
# wrote a ``user:{id}`` key-value overlay that nothing in authentication reads, so
# a ban reported success while the user could still sign in. ``POST
# /api/superadmin/users/{id}/ban`` already writes the SQL row; these now match it.

_USER_ROLE_RANK: dict[str, int] = {"user": 0, "trader": 0, "admin": 1, "superadmin": 2}
_USER_STATUS_VALUES = frozenset({"active", "banned", "suspended", "pending_verification"})


def _tz_utc() -> Any:
    from datetime import timezone

    return timezone.utc


def _user_rank(role: str | None) -> int:
    return _USER_ROLE_RANK.get(role or "", 0)


def _assert_can_manage(caller_role: str, target_role: str | None) -> None:
    """Who may act on whom.

    Only a superadmin may act on a superadmin account. Anyone else may act only on
    users strictly below their own role.
    """
    if target_role == "superadmin" and caller_role != "superadmin":
        raise HTTPException(status_code=403, detail="Only a superadmin can manage a superadmin account")
    if caller_role != "superadmin" and _user_rank(target_role) >= _user_rank(caller_role):
        raise HTTPException(status_code=403, detail="Cannot manage a user with a role at or above your own")


def _user_summary(u: Any) -> dict:
    return {
        "user_id": u.id,
        "email": u.email,
        "username": u.username,
        "role": u.role,
        "status": u.status,
        "plan": u.plan,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login": u.last_login_at.isoformat() if u.last_login_at else None,
    }


def _user_session() -> Any:
    from database.connection import SessionLocal

    return SessionLocal()


@router.get("/users", summary="List all platform users")
async def list_users(
    page: int = 1,
    limit: int = 50,
    search: str | None = None,
    role: str | None = None,
    status: str | None = None,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Return paginated users from the SQL user table, with optional filters."""
    from sqlalchemy import func, or_

    from database.user_models import User

    page = max(1, page)
    limit = min(max(1, limit), 500)
    try:
        db = _user_session()
    except Exception as exc:
        logger.error("list_users: user store unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="User store unavailable") from None
    try:
        q = db.query(User)
        if search:
            like = f"%{search.lower()}%"
            q = q.filter(
                or_(func.lower(User.email).like(like), func.lower(User.username).like(like), User.id == search)
            )
        if role:
            q = q.filter(User.role == role)
        if status:
            q = q.filter(User.status == status)
        total = q.count()
        rows = q.order_by(User.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
        return {"users": [_user_summary(u) for u in rows], "total": total, "page": page, "limit": limit}
    finally:
        db.close()


@router.get("/users/{user_id}", summary="Get a specific user")
async def get_user(
    user_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Return the profile for one user from the SQL user table."""
    from database.user_models import User

    try:
        db = _user_session()
    except Exception as exc:
        logger.error("get_user: user store unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="User store unavailable") from None
    try:
        row = db.query(User).filter_by(id=user_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="User not found")
        return _user_summary(row)
    finally:
        db.close()


@router.patch("/users/{user_id}", summary="Update a user's role or status")
async def update_user(
    user_id: str,
    payload: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Update role, status, plan or email on the SQL user row.

    Role changes cannot exceed the caller's own role, and the caller may only act
    on users below their own role (see ``_assert_can_manage``). Unknown fields are
    ignored.
    """
    from database.user_models import User

    applied: dict = {}
    if "role" in payload and payload["role"] not in _USER_ROLE_RANK:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of: {sorted(_USER_ROLE_RANK)}")
    if "status" in payload and payload["status"] not in _USER_STATUS_VALUES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {sorted(_USER_STATUS_VALUES)}")
    if "email" in payload and not (isinstance(payload["email"], str) and "@" in payload["email"]):
        raise HTTPException(status_code=400, detail="email must be a valid address")

    try:
        db = _user_session()
    except Exception as exc:
        logger.error("update_user: user store unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="User store unavailable") from None
    try:
        row = db.query(User).filter_by(id=user_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="User not found")
        _assert_can_manage(user.role, row.role)
        if "role" in payload and _user_rank(payload["role"]) > _user_rank(user.role):
            raise HTTPException(
                status_code=403,
                detail=f"Cannot assign role '{payload['role']}' that exceeds your own role '{user.role}'",
            )
        for key in ("role", "status", "plan", "email"):
            if key in payload:
                setattr(row, key, payload[key])
                applied[key] = payload[key]
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.error("update_user failed for %s: %s", user_id, exc)
        raise HTTPException(status_code=500, detail="User update failed — check server logs") from None
    finally:
        db.close()
    log_activity(f"User {user_id} updated by {user.sub}: {sorted(applied)}")
    return {"ok": True, "user_id": user_id, "updated": applied}


def _set_user_status(user_id: str, caller: TokenPayload, status: str, reason: str = "") -> dict:
    from database.user_models import User

    if status == "banned" and user_id == caller.sub:
        raise HTTPException(status_code=400, detail="You cannot ban your own account")
    try:
        db = _user_session()
    except Exception as exc:
        logger.error("set_user_status: user store unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="User store unavailable") from None
    try:
        row = db.query(User).filter_by(id=user_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="User not found")
        _assert_can_manage(caller.role, row.role)
        if status == "banned" and row.role == "superadmin":
            # Same rule as POST /api/superadmin/users/{id}/ban.
            raise HTTPException(status_code=403, detail="Cannot ban another superadmin")
        row.status = status
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.error("set_user_status failed for %s: %s", user_id, exc)
        raise HTTPException(status_code=500, detail="User update failed — check server logs") from None
    finally:
        db.close()
    suffix = f" — {reason}" if reason else ""
    log_activity(f"User {user_id} set to {status} by {caller.sub}{suffix}")
    return {"ok": True, "user_id": user_id, "status": status}


@router.post("/users/{user_id}/ban", summary="Ban a user")
async def ban_user(
    user_id: str,
    payload: dict = None,  # type: ignore[assignment]
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Set the user's SQL status to ``banned``; login refuses any non-active status."""
    payload = payload or {}
    return _set_user_status(user_id, user, "banned", str(payload.get("reason", "")))


@router.post("/users/{user_id}/unban", summary="Unban a user")
async def unban_user(
    user_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Set the user's SQL status back to ``active``."""
    return _set_user_status(user_id, user, "active")


def _lookup_user_email(user_id: str) -> str | None:
    """Resolve a user's email from the SQL user row.

    The `user:{id}` key-value namespace is an admin-flags overlay written only
    by ban/suspend/unban; it has never carried an email. The `User` table is
    the real record, and it is what auth/service.py and this file's own KYC
    handler read.
    """
    try:
        from core.app_state import app_state as _state
        from database.user_models import User as _User

        if not _state or not _state.db_session_factory:
            return None
        with _state.db_session_factory() as session:  # pylint: disable=not-callable
            row = session.query(_User).filter_by(id=user_id).first()
            email = getattr(row, "email", None) if row else None
            return email.strip() if isinstance(email, str) and email.strip() else None
    except Exception as exc:
        logger.warning("user email lookup failed for %s: %s", user_id, exc)
        return None


@router.post("/users/{user_id}/reset-password", summary="Trigger password reset email")
async def reset_user_password(
    user_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Trigger the standard password reset flow for a user.

    This does not mint a token. It runs the same
    ``auth/password_reset.send_password_reset_for_email`` path as the anonymous
    ``POST /auth/forgot-password``, so there is one expiry policy, one salt and
    one hashing choice, and the link goes to the user's registered address.

    The token is deliberately absent from the response: an admin who could read
    it could complete the reset and take the account. An admin causes a reset;
    they do not perform one.

    The previous implementation resolved the address from
    ``db_get(f"user:{user_id}")``. Only ban/suspend/unban write that namespace,
    and none of them store an email, so the lookup returned ``""`` for every
    user — and the send it guarded was unreachable anyway, because
    that module exports no such mail facade. The handler
    answered ``{"ok": true, "message": "Password reset email queued"}``
    regardless, so an admin helping a locked-out user saw success while the
    user got nothing.

    It also imported a mail facade that module does not define, so even a
    correct address would not have produced a send.
    """
    import asyncio as _aio

    email = await _aio.to_thread(_lookup_user_email, user_id)
    if not email:
        return {
            "ok": False,
            "user_id": user_id,
            "error": "User not found, or has no email address on file",
        }

    try:
        from auth.password_reset import send_password_reset_for_email

        issued = await _aio.to_thread(send_password_reset_for_email, email)
    except Exception as exc:
        logger.warning("reset_user_password for %s: %s", user_id, exc)
        return {"ok": False, "user_id": user_id, "error": safe_error(exc)}

    if not issued:
        return {"ok": False, "user_id": user_id, "error": "No account is registered for that address"}

    log_activity(f"Password reset triggered for user {user_id} by admin {user.sub}")
    return {"ok": True, "user_id": user_id, "message": "Password reset email sent to the user's registered address"}


@router.get("/audit-log", summary="Paginated audit log")
async def get_audit_log(
    page: int = 1,
    limit: int = 50,
    user_id: str | None = None,
    event_type: str | None = None,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Return paginated audit log entries.

    Reads the ``audit_log`` table first — the append-only, hash-chained record
    ``AuditLogEntry`` writes, whose columns are annotated in database/models.py
    as "Fields required by the superadmin audit/security APIs":
    ``timestamp``, ``event_type``, ``user_id``, ``detail``, ``ip_address``.

    This endpoint never queried it. It read ``db_store`` keys under
    ``audit_event:`` — a prefix nothing in the codebase writes, so that branch
    has always returned nothing — and then fell back to the in-memory
    ``activity_log``, whose entries are ``{"time", "message"}`` and carry none
    of the fields the page displays. The deployed Audit Log therefore reported
    "16 events total" above sixteen rows of ``—``, ``UNKNOWN``, ``—``: the count
    was right, every column was empty, and no actual audit record had ever been
    shown.

    Every source is now normalised to one shape, so a row either has a value or
    the record genuinely lacks it.
    """
    events: list[dict] = []

    # ── Source 1: the real audit table ───────────────────────────────────────
    try:
        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        db = SessionLocal()
        try:
            q = db.query(AuditLogEntry)
            if user_id:
                q = q.filter(AuditLogEntry.user_id == user_id)
            if event_type:
                q = q.filter(AuditLogEntry.event_type == event_type)
            total_rows = q.count()
            rows = q.order_by(AuditLogEntry.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
            events = [_normalise_audit_row(r) for r in rows]
        finally:
            db.close()
        if events or total_rows:
            return {"events": events, "total": total_rows, "page": page, "limit": limit}
    except Exception as exc:
        logger.debug("get_audit_log: audit_log table unavailable: %s", exc)

    # ── Source 2: db_store audit_event:* keys ────────────────────────────────
    try:
        from api.db_store import db_get as _db_g5, db_keys_prefix

        keys = sorted(db_keys_prefix("audit_event:"), reverse=True)
        for key in keys[: limit * 10]:  # over-fetch then filter
            ev = _db_g5(key)
            if ev and isinstance(ev, dict):
                if user_id and ev.get("user_id") != user_id:
                    continue
                if event_type and ev.get("event_type") != event_type:
                    continue
                events.append(_normalise_audit_dict(ev))
    except Exception as exc:
        logger.debug("get_audit_log: %s", exc)

    # ── Source 3: the in-memory activity log ─────────────────────────────────
    if not events:
        raw = [_normalise_audit_dict(e) for e in activity_log]
        if user_id:
            raw = [e for e in raw if e.get("user_id") == user_id]
        if event_type:
            raw = [e for e in raw if e.get("event_type") == event_type]
        events = raw

    total = len(events)
    offset = (page - 1) * limit
    return {"events": events[offset : offset + limit], "total": total, "page": page, "limit": limit}


def _normalise_audit_row(row: Any) -> dict:
    """One ``AuditLogEntry`` → the shape the Audit Log page renders."""
    ts = getattr(row, "timestamp", None) or getattr(row, "created_at", None)
    return {
        "id": str(getattr(row, "id", "") or ""),
        "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else (str(ts) if ts else None),  # type: ignore[union-attr]
        "user_id": getattr(row, "user_id", None) or getattr(row, "actor", None),
        "event_type": getattr(row, "event_type", None) or getattr(row, "action", None),
        "detail": getattr(row, "detail", None) or getattr(row, "data_json", None),
        "ip_address": getattr(row, "ip_address", None),
        "level": getattr(row, "level", None),
        "category": getattr(row, "category", None),
    }


def _normalise_audit_dict(ev: dict) -> dict:
    """Any legacy record → the same shape.

    ``activity_log`` entries are ``{"time": <float>, "message": <str>}``. Passed
    through untouched they render as an entirely blank row; mapped, they are at
    least a timestamped system message.
    """
    ts = ev.get("timestamp") or ev.get("time") or ev.get("created_at")
    if isinstance(ts, int | float):
        ts = _import_datetime().fromtimestamp(ts, _import_utc()).isoformat()
    return {
        "id": str(ev.get("id", "") or ""),
        "timestamp": ts,
        "user_id": ev.get("user_id") or ev.get("actor"),
        "event_type": ev.get("event_type") or ev.get("action") or ("system" if ev.get("message") else None),
        "detail": ev.get("detail") or ev.get("message") or ev.get("data_json"),
        "ip_address": ev.get("ip_address") or ev.get("ip"),
        "level": ev.get("level"),
        "category": ev.get("category"),
    }


# ── System backup trigger ─────────────────────────────────────────────────────


@router.post("/backup/trigger", summary="Trigger a system backup")
async def trigger_backup(
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Trigger an immediate system backup (config, DB snapshot, strategy files)."""
    import time as _t

    backup_id = f"backup_{int(_t.time())}"
    backed_up: list[str] = []

    # Config backup
    try:
        import shutil
        from pathlib import Path as _P

        cfg_src = _P(__file__).parent.parent / "config"
        cfg_dst = _P(__file__).parent.parent / "backups" / backup_id / "config"
        cfg_dst.mkdir(parents=True, exist_ok=True)
        for f in cfg_src.glob("*.json"):
            shutil.copy2(f, cfg_dst / f.name)
        backed_up.append("config")
    except Exception as exc:
        logger.debug("backup config: %s", exc)

    # DB config store backup
    try:
        from api.db_store import db_keys_prefix, db_get as _db_g6
        from pathlib import Path as _P2
        import json as _json

        keys = db_keys_prefix("")
        snapshot = {k: _db_g6(k) for k in keys}
        dst = _P2(__file__).parent.parent / "backups" / backup_id
        dst.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread((dst / "db_snapshot.json").write_text, _json.dumps(snapshot, default=str))
        backed_up.append("db_store")
    except Exception as exc:
        logger.warning("backup db_store: %s", exc)

    result = {
        "ok": bool(backed_up),
        "backup_id": backup_id,
        "backed_up": backed_up,
        "created_at": _import_datetime().now(_import_utc()).isoformat(),
    }
    if not backed_up:
        # Nothing was written: reporting success here would hide a failed backup.
        result["error"] = "Backup failed: neither the config nor the store snapshot was written"
    return result


_SYSTEM_SETTINGS_DEFAULTS: dict = {
    "maintenance_mode": False,
    "maintenance_message": "",
    "rate_limit_enabled": True,
    "rate_limit_requests_per_minute": 60,
    "max_concurrent_users": 10_000,
    "session_timeout_minutes": 60,
    "log_level": "INFO",
    "debug_mode": False,
    "enable_paper_trading": True,
    "enable_live_trading": False,
    "max_open_positions": 10,
    "data_refresh_interval": 30,
    "cache_ttl_seconds": 300,
    "backup_enabled": True,
    "backup_frequency": "daily",
}

_SYSTEM_SETTINGS_ALLOWED = set(_SYSTEM_SETTINGS_DEFAULTS.keys())

_SYSTEM_SETTINGS_KEY = "system_settings:global"


def _load_system_settings() -> dict:
    try:
        from core.config_store import config_store as _cs

        stored = _cs.get(_SYSTEM_SETTINGS_KEY)
        if stored:
            return {**_SYSTEM_SETTINGS_DEFAULTS, **stored}
    except Exception:  # nosec B110  # noqa: S110
        pass
    return dict(_SYSTEM_SETTINGS_DEFAULTS)


def _save_system_settings(data: dict) -> bool:
    """Persist system settings. Returns False when the store did not accept them."""
    try:
        from core.config_store import config_store as _cs

        return bool(_cs.set(_SYSTEM_SETTINGS_KEY, data))
    except Exception as exc:
        logger.warning("system settings not persisted: %s", exc)
        return False


@router.get("/settings/system", summary="Get system-level admin settings")
def get_system_settings(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Return system-level settings (maintenance mode, feature flags, rate limits)."""
    return _load_system_settings()


@router.post("/settings/system", summary="Update system-level admin settings")
def update_system_settings(
    payload: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Update system-level settings. Only known keys are accepted."""
    current = _load_system_settings()
    updated_keys = {}
    for k, v in payload.items():
        if k in _SYSTEM_SETTINGS_ALLOWED:
            current[k] = v
            updated_keys[k] = v
    persisted = _save_system_settings(current)
    # ok reports whether the change was stored. A refused write is a failure,
    # not a success with nothing saved.
    return {"ok": persisted, "persisted": persisted, "updated": updated_keys}


# ── Maintenance mode ──────────────────────────────────────────────────────────

_maintenance_state: dict = {"maintenance_mode": False, "maintenance_message": ""}


@router.get("/maintenance", summary="Get maintenance mode status")
def get_maintenance(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Return current maintenance mode state."""
    try:
        from core.config_store import config_store as _cs

        stored = _cs.get("admin:maintenance")
        if stored:
            return stored
    except Exception:  # nosec B110  # noqa: S110
        pass
    return dict(_maintenance_state)


@router.post("/maintenance", summary="Toggle maintenance mode")
def set_maintenance(
    payload: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Enable or disable maintenance mode platform-wide."""
    enabled = bool(payload.get("enabled", False))
    message = str(payload.get("message", ""))
    state = {"maintenance_mode": enabled, "maintenance_message": message}
    _maintenance_state.update(state)
    persisted = False
    try:
        from core.config_store import config_store as _cs

        persisted = bool(_cs.set("admin:maintenance", state))
    except Exception as exc:
        logger.warning("maintenance state not persisted: %s", exc)
    # propagated: other pods read this key. False means they will not see the change.
    propagated = False
    try:
        import redis as _redis

        rc = _redis.Redis.from_url(  # type: ignore[attr-defined]
            redis_url_with_password(_os.environ.get("REDIS_URL", "redis://localhost:6379/0")),
            socket_connect_timeout=0.5,
            socket_timeout=1.5,
        )
        import json as _json

        rc.set("platform:maintenance", _json.dumps(state))
        propagated = True
    except Exception as exc:
        logger.warning("maintenance state not published to Redis: %s", exc)
    log_activity(f"Maintenance mode {'enabled' if enabled else 'disabled'} by {user.sub}")
    return {"ok": persisted or propagated, "persisted": persisted, "propagated": propagated, **state}


# ── Broadcast message ─────────────────────────────────────────────────────────


@router.post("/broadcast", summary="Broadcast a platform-wide message to all users")
def broadcast_message(
    payload: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Push a broadcast notification to all connected users via Redis pub/sub."""
    import json as _json
    import uuid as _uuid
    from datetime import datetime, timezone

    title = str(payload.get("title", ""))
    body = str(payload.get("body", ""))
    msg_type = str(payload.get("type", "info"))
    if not title:
        raise HTTPException(status_code=400, detail="title is required")

    msg = {
        "id": str(_uuid.uuid4()),
        "title": title,
        "body": body,
        "type": msg_type,
        "created_by": user.sub,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    delivered = False
    try:
        import redis as _redis

        rc = _redis.Redis.from_url(  # type: ignore[attr-defined]
            redis_url_with_password(_os.environ.get("REDIS_URL", "redis://localhost:6379/0")),
            socket_connect_timeout=0.5,
            socket_timeout=1.5,
        )
        rc.lpush("platform:broadcasts", _json.dumps(msg))
        rc.ltrim("platform:broadcasts", 0, 49)
        rc.publish("platform:broadcast", _json.dumps(msg))
        delivered = True
    except Exception as exc:
        logger.warning("broadcast not delivered: %s", exc)

    log_activity(f"Broadcast sent by {user.sub}: [{msg_type}] {title}")
    # delivered is False when Redis was unreachable: logged, but no pod received it.
    return {"ok": delivered, "delivered": delivered, "message_id": msg["id"]}


# ── Test SMTP ─────────────────────────────────────────────────────────────────


@router.post("/settings/test-smtp", summary="Send a test email to verify SMTP configuration")
async def test_smtp(
    payload: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Send a test email to the admin's address to verify SMTP settings.

    This previously imported a factory that `core.email_service` does not
    define, so it raised ImportError into its own handler and reported
    `ok: false` no matter how SMTP was configured — the panel could never
    confirm a working setup.
    `_send` is the real sender, and it returns a bool rather than raising, so
    a refused delivery is reported as a failure instead of a silent success.
    """
    recipient = payload.get("email") or user.sub
    if not recipient:
        return {"ok": False, "error": "No recipient address"}

    import asyncio as _aio

    body = "This is a test email from the HOPEFX admin panel. SMTP is configured correctly."
    try:
        from core.email_service import _send, active_transport

        transport = active_transport()
        if transport is None:
            # _send would answer True here — it logs the message rather than
            # sending it, which is right for a signup email in dev and useless
            # for the one endpoint whose job is to detect this exact state.
            return {
                "ok": False,
                "error": "No mail transport is configured; set SENDGRID_API_KEY or the SMTP_* variables",
            }

        delivered = await _aio.to_thread(
            _send,
            recipient,
            "HOPEFX SMTP Test",
            f"<p>{body}</p>",
            body,
        )
    except Exception as exc:
        logger.warning("SMTP test failed: %s", exc)
        return {"ok": False, "error": safe_error(exc)}

    if not delivered:
        return {"ok": False, "transport": transport, "error": "The mail provider refused the message"}
    return {"ok": True, "sent_to": recipient, "transport": transport}
