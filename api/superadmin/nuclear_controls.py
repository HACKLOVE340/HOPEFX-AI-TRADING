# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
api/superadmin/nuclear_controls.py
====================================
Nuclear Emergency Controls sub-router.
Wires to the real KillSwitch and risk orchestrator.

Routes
------
GET  /superadmin/nuclear/status          — current nuclear/kill-switch state
POST /superadmin/nuclear/halt            — emergency halt all trading
POST /superadmin/nuclear/resume          — resume trading
POST /superadmin/nuclear/hedge/activate  — activate emergency hedge
POST /superadmin/nuclear/hedge/deactivate — deactivate hedge
POST /superadmin/nuclear/risk-override   — override max risk parameters
GET  /superadmin/nuclear/log             — nuclear event log
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from api.auth import TokenPayload
from api.error_details import safe_error
from ._shared import require_superadmin_2fa, _utcnow, _log_superadmin_action

from ._store import store_unavailable, sync_store

logger = logging.getLogger(__name__)
router = APIRouter()

_NUCLEAR_LOG_KEY = "superadmin:nuclear:log"
_HEDGE_STATE_KEY = "superadmin:nuclear:hedge"


#: Strong references to in-flight broadcast tasks.
#:
#: The event loop keeps only a WEAK reference to a task, so a bare
#: `asyncio.create_task(...)` whose result nobody holds may be garbage-collected
#: before it runs. For an emergency-halt banner that means the operator's
#: warning silently never appears. Tasks discard themselves on completion.
_BACKGROUND_TASKS: set = set()

#: How long to wait for the halt/resume banner before reporting it undelivered.
#: Short: an operator waiting on an emergency stop must not wait on a slow
#: WebSocket fan-out, but "we could not tell anyone" is worth knowing.
_BROADCAST_TIMEOUT_S = 2.0


async def _broadcast_or_report(channel: str, message: dict, *, what: str) -> str:
    """Send `message`, and say whether it arrived.

    Returns a leg status the caller puts in its response. Awaited rather than
    fired and forgotten: the caller is already async, and awaiting is the only
    way to report delivery truthfully.

    Failures log at ERROR, not DEBUG. These used to be
    `logger.debug("... broadcast skipped: %s", exc)` — and DEBUG is off in
    production, so a halt nobody was told about left no trace at all. A handler
    around a safety action logs louder, not quieter.
    """
    import asyncio as _asyncio

    try:
        from api.ws_live import get_live_manager

        coro = get_live_manager().broadcast(channel, message)
        task = _asyncio.ensure_future(coro)
        _BACKGROUND_TASKS.add(task)
        task.add_done_callback(_BACKGROUND_TASKS.discard)
        await _asyncio.wait_for(_asyncio.shield(task), timeout=_BROADCAST_TIMEOUT_S)
        return "sent"
    except TimeoutError:
        # The task keeps running — it is still referenced — but we will not
        # hold the operator's response open waiting for it.
        logger.error("%s broadcast did not complete within %.1fs", what, _BROADCAST_TIMEOUT_S)
        return f"timeout after {_BROADCAST_TIMEOUT_S}s"
    except Exception as exc:
        logger.error("%s broadcast FAILED — no client was told: %s", what, exc, exc_info=True)
        return f"failed: {exc.__class__.__name__}"


def _get_kill_switch() -> Any | None:
    """Return the global KillSwitch instance if available."""
    try:
        # Try to get the singleton from app state
        try:
            from api.admin import app_state

            if app_state and hasattr(app_state, "kill_switch"):
                return app_state.kill_switch
        except Exception:  # nosec B110  # noqa: S110
            pass
        # Fall back to the module-level singleton. It is named `kill_switch`
        # (kill_switch.py) — this used to look for `_instance`, which exists
        # nowhere in that module, so together with the app_state branch above
        # (AppState defines no kill_switch attribute) this function returned
        # None on every call and the in-process kill switch was never touched.
        try:
            import kill_switch as _ks_mod

            return getattr(_ks_mod, "kill_switch", None)
        except Exception:  # nosec B110  # noqa: S110
            pass
    except Exception:  # nosec B110  # noqa: S110
        pass
    return None


def _append_nuclear_log(event: str, detail: dict, actor: str) -> None:
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get(_NUCLEAR_LOG_KEY)
            log = json.loads(raw) if raw else []
            log.insert(
                0,
                {
                    "event": event,
                    "detail": detail,
                    "actor": actor,
                    "timestamp": _utcnow().isoformat(),
                },
            )
            rc.set(_NUCLEAR_LOG_KEY, json.dumps(log[:200]), ex=86400 * 90)
    except Exception:  # nosec B110  # noqa: S110
        pass


@router.get("/nuclear/status")
async def get_nuclear_status(
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict[str, Any]:
    ks = _get_kill_switch()
    # None = unknown: no switch found, or it could not be read. It used to be
    # False, which shows "trading allowed" for a switch nobody could check.
    kill_switch_active: bool | None = None
    kill_switch_reason = None
    if ks is not None:
        # is_active is a method: bool(bound method) is always True, so this
        # reported every kill switch as active once resolution started working.
        _is_active = getattr(ks, "is_active", None)
        try:
            raw = _is_active() if callable(_is_active) else getattr(ks, "enabled", None)
        except Exception as exc:
            logger.error("nuclear status: kill switch unreadable: %s", type(exc).__name__)
            raw = None
        kill_switch_active = raw if isinstance(raw, bool) else None
        kill_switch_reason = getattr(ks, "reason", None)

    # The two flags below are the page an operator reads to confirm what the controls above did,
    # and both used to answer `False` / `{}` from `except Exception: pass`. "The store did not
    # answer" and "no hedge is active" were the same screen — which, next to a halt button, is the
    # dangerous direction: a trading dashboard can afford a stale number, an incident dashboard
    # cannot afford an invented all-clear.
    #
    # They now share one reader, and an unreadable flag carries `unavailable_reason`. The booleans
    # stay `False` when the store is silent — this response has no way to say "unknown" in a bool,
    # so the honest field is the reason next to it and the `state_availability` the caller checks.
    hedge_active = False
    hedge_params: dict = {}
    risk_override: dict = {}
    reasons: list[str] = []

    def _read_flag(key: str, *, what: str) -> tuple[dict | None, str | None]:
        try:
            from cache.redis_client import get_sync_redis_client

            rc = get_sync_redis_client()
            if rc is None:
                return None, f"{what}_store_unreachable"
            raw = rc.get(key)
        except Exception as exc:
            logger.warning("%s flag unreadable: %s", what, exc)
            return None, f"{what}_store_unreadable"
        if raw is None:
            return {}, None
        try:
            parsed = json.loads(raw)
        except Exception as exc:
            logger.warning("%s flag holds unreadable JSON: %s", what, exc)
            return None, f"{what}_flag_unreadable"
        return (parsed if isinstance(parsed, dict) else {}), None

    hedge_flag, hedge_reason = _read_flag(_HEDGE_STATE_KEY, what="hedge")
    if hedge_reason:
        reasons.append(hedge_reason)
    else:
        hedge_active = bool((hedge_flag or {}).get("active", False))
        hedge_params = (hedge_flag or {}).get("params", {})

    override_flag, override_reason = _read_flag("superadmin:nuclear:risk_override", what="risk_override")
    if override_reason:
        reasons.append(override_reason)
    else:
        risk_override = override_flag or {}

    # "Active" here has to mean "and honoured by the trade path right now", not "a payload is
    # stored under the key" — the gap between those two sentences is the finding this page used to
    # paper over. So the verdict comes from `risk.manager`'s own resolver, which is the code that
    # decides, rather than from a second expiry check that could disagree with it.
    risk_override_state = "unreachable" if override_reason else "none"
    if risk_override:
        try:
            from risk.manager import get_risk_manager

            risk_override_state = get_risk_manager().risk_override()["state"]
        except Exception as exc:
            logger.warning("risk_override: the deciding resolver could not be consulted: %s", exc)
            risk_override_state = "unverifiable"
            if "risk_override_resolver_unavailable" not in reasons:
                reasons.append("risk_override_resolver_unavailable")

    return {
        "kill_switch_active": kill_switch_active,
        "kill_switch_reason": kill_switch_reason,
        "hedge_active": hedge_active,
        "hedge_params": hedge_params,
        # Three fields because two are not enough to be honest: a stored grant that has expired,
        # and a stored grant that is malformed, both read as `False` with no way to tell them
        # apart. `state` is the resolver's own word for it.
        # "Active" means "honoured by the trade path right now". Since the owner decision of
        # 2026-11-29 a stored grant changes no per-position cap (`RiskManager.
        # effective_position_cap_pct`), so it is never active, whatever `risk_override_state` says
        # about the stored payload. The orchestrator budget `max_risk_override` may have set is a
        # separate leg and is reported by that route's response.
        "risk_override_active": False,
        "risk_override_widens_position_cap": False,
        "risk_override_state": risk_override_state,
        "risk_override_expired": risk_override_state == "expired",
        "risk_override": risk_override,
        # `measured` when the store answered, `unavailable` when it did not — the same two words the
        # alert and whitelabel readers in this package use, so a dashboard reads one vocabulary.
        "state_availability": "unavailable" if reasons else "measured",
        "unavailable_reason": reasons[0] if reasons else None,
        "checked_at": _utcnow().isoformat(),
    }


@router.post("/nuclear/halt")
async def nuclear_halt(
    body: dict,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    # This handler used to end in an unconditional
    #
    #     return {"ok": True, "kill_switch_active": True, "reason": reason}
    #
    # reached by four paths that halted nothing: no kill switch resolved
    # (`if ks is not None` skipped everything), activation raised, the
    # cross-pod Redis write failed inside `except Exception: pass`, or there
    # was no Redis client at all. This is the control of last resort, and it
    # reported success for work that did not happen.
    #
    # Each leg now returns its own outcome and the response carries them, so an
    # operator can see WHICH parts of the fleet actually stopped.
    reason = body.get("reason", "Superadmin emergency halt")
    legs: dict[str, str] = {}
    warnings: list[str] = []

    # ── Leg 1: this pod ──────────────────────────────────────────────────────
    ks = _get_kill_switch()
    local_halted = False
    if ks is None:
        legs["local"] = "no_switch"
        warnings.append("No kill switch is available in this process — nothing was halted locally.")
        logger.error("nuclear_halt: no kill switch available; NOTHING was halted locally")
    else:
        try:
            # activate() is synchronous — awaiting its None return raises
            # TypeError, which the handler below logged as an activation error.
            if hasattr(ks, "activate"):
                ks.activate(reason)
            elif hasattr(ks, "enable"):
                ks.enable(reason=reason)
            else:
                raise AttributeError("kill switch exposes neither activate() nor enable()")
            local_halted = True
            legs["local"] = "activated"
        except Exception as exc:
            legs["local"] = f"failed: {exc.__class__.__name__}"
            warnings.append(f"Local kill switch did NOT activate: {safe_error(exc)}")
            logger.error("Kill switch activate error: %s", exc, exc_info=True)

    # ── Leg 2: every other pod ───────────────────────────────────────────────
    # This is the leg whose silent failure was most dangerous: the local halt
    # works, so nothing looks wrong, and the rest of the fleet keeps trading
    # until somebody notices a fill.
    propagated = False
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc is None:
            legs["propagation"] = "no_client"
            warnings.append("No Redis client — the halt did NOT propagate. Other pods are still trading.")
            logger.error("nuclear_halt: no Redis client; halt did NOT propagate to other pods")
        else:
            rc.set("kill_switch:active", "1", ex=86400)
            rc.set("kill_switch:reason", reason, ex=86400)
            propagated = True
            legs["propagation"] = "written"
    except Exception as exc:
        legs["propagation"] = f"failed: {exc.__class__.__name__}"
        warnings.append(
            f"The halt did NOT propagate to other pods ({safe_error(exc)}). "
            "Halt them directly before assuming trading has stopped."
        )
        logger.error("nuclear_halt: cross-pod propagation FAILED: %s", exc, exc_info=True)

    _append_nuclear_log("HALT", {"reason": reason, "legs": legs}, user.sub)
    _log_superadmin_action(user, "nuclear_halt", {"reason": reason, "legs": legs})

    # ── Leg 3: tell everyone watching ────────────────────────────────────────
    legs["broadcast"] = await _broadcast_or_report(
        "system",
        {
            "type": "nuclear_halt",
            "data": {
                "reason": reason,
                "activated_by": user.sub,
                "timestamp": _utcnow().isoformat(),
            },
        },
        what="nuclear_halt",
    )

    anything_halted = local_halted or propagated
    if not anything_halted:
        # The emergency control did not function at all. A 200 here would be
        # the worst possible answer.
        raise HTTPException(
            status_code=500,
            detail={
                "message": "EMERGENCY HALT FAILED — nothing was halted. Stop trading manually.",
                "legs": legs,
                "warnings": warnings,
            },
        )

    return {
        "ok": local_halted and propagated,
        "kill_switch_active": anything_halted,
        "reason": reason,
        "legs": legs,
        "warnings": warnings,
    }


@router.post("/nuclear/resume")
async def nuclear_resume(
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    # Held to the same standard as the halt, and worth as much in the other
    # direction: a resume that clears this pod but not Redis leaves the rest of
    # the fleet halted while the operator believes trading is back, and they
    # find out from a fill that never arrives.
    legs: dict[str, str] = {}
    warnings: list[str] = []

    ks = _get_kill_switch()
    local_cleared = False
    if ks is None:
        legs["local"] = "no_switch"
        warnings.append("No kill switch in this process — nothing was cleared locally.")
        logger.error("nuclear_resume: no kill switch available; nothing cleared locally")
    else:
        try:
            # deactivate() is synchronous — see the note in nuclear_halt.
            if hasattr(ks, "deactivate"):
                ks.deactivate()
            elif hasattr(ks, "disable"):
                ks.disable()
            else:
                raise AttributeError("kill switch exposes neither deactivate() nor disable()")
            local_cleared = True
            legs["local"] = "cleared"
        except Exception as exc:
            legs["local"] = f"failed: {exc.__class__.__name__}"
            warnings.append(f"Local kill switch did NOT clear: {safe_error(exc)}")
            logger.error("Kill switch deactivate error: %s", exc, exc_info=True)

    propagated = False
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc is None:
            legs["propagation"] = "no_client"
            warnings.append("No Redis client — other pods remain halted.")
            logger.error("nuclear_resume: no Redis client; other pods remain halted")
        else:
            rc.delete("kill_switch:active")
            rc.delete("kill_switch:reason")
            propagated = True
            legs["propagation"] = "cleared"
    except Exception as exc:
        legs["propagation"] = f"failed: {exc.__class__.__name__}"
        warnings.append(f"The resume did NOT propagate ({safe_error(exc)}). Other pods remain halted.")
        logger.error("nuclear_resume: cross-pod propagation FAILED: %s", exc, exc_info=True)

    _append_nuclear_log("RESUME", {"legs": legs}, user.sub)
    _log_superadmin_action(user, "nuclear_resume", {"legs": legs})

    legs["broadcast"] = await _broadcast_or_report(
        "system",
        {
            "type": "system_event",
            "data": {
                "event": "nuclear_resume",
                "message": "Trading resumed by superadmin.",
                "activated_by": user.sub,
                "timestamp": _utcnow().isoformat(),
            },
        },
        what="nuclear_resume",
    )

    return {
        "ok": local_cleared and propagated,
        "kill_switch_active": not (local_cleared and propagated),
        "legs": legs,
        "warnings": warnings,
    }


def _write_state(rc: Any, key: str, payload: dict, *, control: str, ex: int = 86400) -> str:
    """Store the control's state and say which of the outcomes actually happened.

    These three controls each ended in `except Exception: pass` around their `rc.set`, which made
    the bookkeeping failure invisible in exactly the way that matters: the flag is what
    `GET /nuclear/status` reads back, so a control that could not write shows the operator "never
    set" while it had already answered `{"ok": true}`, and the two halves of the platform disagree
    about the risk posture during the incident. A leg status is returned instead of swallowed and
    the caller decides what it means.
    """
    try:
        rc.set(key, json.dumps(payload), ex=ex)
        return "written"
    except Exception as exc:
        logger.error("%s: nuclear state write FAILED: %s", control, exc, exc_info=True)
        return f"failed: {exc.__class__.__name__}"


def _rollback_state(rc: Any, key: str, *, control: str) -> str:
    """Undo a flag write when the effect it records did not happen.

    Leaving `{"active": true}` behind would be the mirror image of the original bug: a stored claim
    of a hedge that no longer exists. A failed rollback is therefore its own warning, because now
    the store and the account disagree and somebody has to be told which is right.
    """
    try:
        rc.delete(key)
        return "rolled_back"
    except Exception as exc:
        logger.error("%s: nuclear state ROLLBACK FAILED: %s", control, exc, exc_info=True)
        return f"rollback_failed: {exc.__class__.__name__}"


def _resolve_orchestrator(control: str) -> tuple[Any | None, str, list[str]]:
    """The orchestrator that can actually place a hedge, or why there is none.

    Returns ``(orchestrator, leg, warnings)``. `api/nuclear.py` already imports it this way and
    refuses with 503 when the import fails; the superadmin copy swallowed the same failure.
    """
    warnings: list[str] = []
    try:
        from risk.orchestrator import risk_orchestrator
    except Exception as exc:
        logger.error("%s: risk orchestrator unavailable: %s", control, exc, exc_info=True)
        return (
            None,
            "unavailable",
            [
                f"The risk orchestrator could not be loaded ({safe_error(exc)}). {control} did NOT change the account's risk."
            ],
        )
    return risk_orchestrator, "resolved", warnings


@router.post("/nuclear/hedge/activate")
async def activate_hedge(
    body: dict,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    """Place the emergency hedge, and report whether the venue took it.

    Until now this handler never placed anything. It called::

        if hasattr(risk_orchestrator, "activate_hedge"):
            await risk_orchestrator.activate_hedge(**body)

    and the orchestrator's method is named `activate_hedge_mode(symbol=...)`
    (`risk/orchestrator.py:304`). The `hasattr` was therefore never true, the `try` had nothing to
    raise, and the route fell through to `{"ok": true, "hedge_active": true}` having written a flag
    that no risk code reads. An operator who pressed this during a blow-up believed the account was
    hedged while it carried naked exposure — the one control whose entire job is to reduce it.

    `api/nuclear.py::activate_hedge` is the sibling that was already correct ("ok only when the
    venue took the order", F81); this is that contract, with the cross-pod flag and its legs added.
    """
    rc = sync_store()
    if rc is None:
        return store_unavailable("activate_hedge")

    legs: dict[str, str] = {}
    warnings: list[str] = []

    orch, leg, warn = _resolve_orchestrator("activate_hedge")
    warnings += warn
    placed: Any = False
    if orch is not None:
        activate = getattr(orch, "activate_hedge_mode", None)
        if not callable(activate):
            # Kept as a refusal rather than a fallback: the point of this branch is that a name
            # drift is what created the lie, so the code now says so out loud instead of skipping.
            legs["orchestrator"] = "no_such_method"
            warnings.append("The risk orchestrator exposes no `activate_hedge_mode`. No hedge was placed.")
            logger.error("activate_hedge: risk orchestrator has no activate_hedge_mode; NOTHING was placed")
        else:
            symbol = str(body.get("symbol") or body.get("instrument") or "XAU_USD")
            try:
                # The orchestrator returns True only when the venue accepted the order and gave
                # back an id; a rejected order leaves `_hedge_active` false by design (F81).
                placed = bool(await activate(symbol))
                legs["orchestrator"] = "hedged" if placed else "refused"
            except Exception as exc:
                legs["orchestrator"] = f"failed: {exc.__class__.__name__}"
                warnings.append(f"The hedge order raised: {safe_error(exc)}")
                logger.error("activate_hedge FAILED: %s", exc, exc_info=True)

    # The flag is written only when a hedge exists, so /nuclear/status cannot disagree with the
    # account. Writing it first and refusing afterwards is how the old code produced that split.
    if placed:
        legs["state"] = _write_state(
            rc,
            _HEDGE_STATE_KEY,
            {"active": True, "params": body, "activated_at": _utcnow().isoformat(), "activated_by": user.sub},
            control="activate_hedge",
        )
        if legs["state"] != "written":
            warnings.append(
                "The hedge is live at the venue but its state could not be stored — other pods and "
                "this page will not show it. Do not rely on the fleet seeing this hedge."
            )
    else:
        legs["state"] = "not_written"
        if "no_such_method" not in legs.values() and legs.get("orchestrator") != "unavailable":
            # A refusal from the venue is a real answer about the account; a missing collaborator is
            # a broken deployment. Both mean "unhedged", and both refuse below.
            warnings.append("The venue did not accept the hedge order — the account is UNHEDGED.")

    _append_nuclear_log("HEDGE_ACTIVATE", {"legs": legs, "requested": body}, user.sub)
    _log_superadmin_action(user, "nuclear_hedge_activate", {"legs": legs, **body})

    if not placed:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "The emergency hedge was NOT placed — the account is unhedged.",
                "legs": legs,
                "warnings": warnings,
            },
        )

    return {
        "ok": legs.get("state") == "written",
        "hedge_active": True,
        "legs": legs,
        "warnings": warnings,
    }


@router.post("/nuclear/hedge/deactivate")
async def deactivate_hedge(
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    """Close the hedge, and only clear the flag once the venue let the positions go.

    The mirror of activate: `deactivate_hedge_mode()` returns True only when every hedge closed
    (F81's other half — clearing the position list on a rejected close left a live, untracked
    short). Here the old code skipped the call for the same `hasattr` reason and answered
    `{"ok": true, "hedge_active": false}`, which is the *less* safe direction to be wrong in: a
    superadmin who believes the hedge was closed stops watching a position that is still open.
    """
    rc = sync_store()
    if rc is None:
        return store_unavailable("deactivate_hedge")

    legs: dict[str, str] = {}
    warnings: list[str] = []

    orch, leg, warn = _resolve_orchestrator("deactivate_hedge")
    warnings += warn
    closed = False
    if orch is not None:
        deactivate = getattr(orch, "deactivate_hedge_mode", None)
        if not callable(deactivate):
            legs["orchestrator"] = "no_such_method"
            warnings.append("The risk orchestrator exposes no `deactivate_hedge_mode`. Nothing was closed.")
        else:
            try:
                closed = bool(await deactivate())
                legs["orchestrator"] = "closed" if closed else "refused"
            except Exception as exc:
                legs["orchestrator"] = f"failed: {exc.__class__.__name__}"
                warnings.append(f"Closing the hedge raised: {safe_error(exc)}")
                logger.error("deactivate_hedge FAILED: %s", exc, exc_info=True)

    if closed:
        legs["state"] = _write_state(
            rc,
            _HEDGE_STATE_KEY,
            {"active": False, "deactivated_at": _utcnow().isoformat(), "deactivated_by": user.sub},
            control="deactivate_hedge",
        )
        if legs["state"] != "written":
            warnings.append(
                "The hedge is closed but the stored flag could not be updated — /nuclear/status may still read 'hedged'."
            )
    else:
        # Positions are still open, so the flag must stay set. This is the case where refusing
        # without touching anything is the correct behaviour, unlike activate.
        legs["state"] = "left_active"
        warnings.append("The hedge could not be fully closed — the positions may still be open.")

    _append_nuclear_log("HEDGE_DEACTIVATE", {"legs": legs}, user.sub)
    _log_superadmin_action(user, "nuclear_hedge_deactivate", {"legs": legs})

    if not closed:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "The hedge was NOT closed — treat these positions as still open.",
                "legs": legs,
                "warnings": warnings,
            },
        )

    return {"ok": legs.get("state") == "written", "hedge_active": False, "legs": legs, "warnings": warnings}


@router.post("/nuclear/risk-override")
async def max_risk_override(
    body: dict,
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    """Set the global max-risk budget, and say who received it.

    Two dead ends here were reported as one success:

    * `hasattr(RiskManager, "_instance")` — `risk/manager.py` has no `_instance` attribute; it
      exposes `get_risk_manager()`. The live manager therefore never received the override, and the
      `hasattr(rm.config, k)` guard inside it silently skipped any key the config did not carry.
    * the stored key `superadmin:nuclear:risk_override` is read back only by `GET /nuclear/status`
      on this page — no risk code consults it. So "override applied" was a statement about a
      display value.

    The budget now goes where `api/nuclear.py::set_max_risk` puts it, through
    `risk_orchestrator.set_max_risk()`, and the response carries both legs plus the value the
    orchestrator actually holds, read back after the call rather than echoed from the request.
    """
    # An override without an expiry is a new default that nobody re-reads, so the route will not
    # store one. The window is `risk.manager`'s own constant rather than a second number that
    # could drift out of agreement with the code enforcing it.
    from risk.manager import _RISK_OVERRIDE_MAX_HOURS, RiskManager

    now = _utcnow()
    requested_hours = body.get("expires_in_hours")
    if requested_hours is None:
        hours = _RISK_OVERRIDE_MAX_HOURS  # a body that says nothing still expires
    else:
        try:
            hours = float(requested_hours)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "error": "risk_override_expiry_unparseable",
                "detail": f"`expires_in_hours` must be a number of hours, got {requested_hours!r}.",
            }
        if hours <= 0:
            return {
                "ok": False,
                "error": "risk_override_expiry_not_in_the_future",
                "detail": "the grant would already be expired when stored, so it is refused.",
            }
    if hours > _RISK_OVERRIDE_MAX_HOURS:
        # Refused rather than clamped: silently shortening a grant changes what two people agreed
        # to, and the person who asked for 12 hours must be told they have 4.
        return {
            "ok": False,
            "error": "risk_override_expiry_too_long",
            "detail": (
                f"the emergency window is {_RISK_OVERRIDE_MAX_HOURS:g} h; ask for a shorter grant "
                "or change `RISK_MAX_POSITION_PCT` / the risk config, which is the reviewed path."
            ),
            "max_hours": _RISK_OVERRIDE_MAX_HOURS,
            "requested_hours": hours,
        }
    expires_at = now + timedelta(hours=hours)
    override = {
        **body,
        "set_by": user.sub,
        "set_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
    # Resolved through the same function the trade path uses, so a grant that would be refused at
    # sizing time is refused here instead of being stored and displayed as if it worked.
    trade_cap = RiskManager._override_cap(override)
    if trade_cap is None:
        return {
            "ok": False,
            "error": "risk_override_has_no_widening",
            "detail": (
                "no usable ceiling in the body; the trade path reads `max_position_size_pct` / "
                "`fraction` / `max_risk_fraction` as fractions of equity and `max_risk_pct` / "
                "`risk_pct` as percents. Nothing was stored, so nothing changed."
            ),
            # The same keys every other answer from this route carries. A refusal that omits
            # `stored`/`enforced_live`/`warnings` is the shape defect this file had before: a
            # caller reading `legs` off the response got a KeyError on the refusal path only.
            "stored": False,
            "enforced_live": False,
            "warnings": [
                "The request carried no usable `fraction`, so nothing was stored and the live ceiling is unchanged.",
            ],
            "keys_seen": sorted(body),
        }
    rc = sync_store()
    if rc is None:
        return store_unavailable("max_risk_override")

    legs: dict[str, str] = {}
    warnings: list[str] = []

    orch, leg, warn = _resolve_orchestrator("max_risk_override")
    warnings += warn
    enforced = None
    if orch is not None and hasattr(orch, "set_max_risk"):
        fraction = body.get("fraction", body.get("max_risk_pct", body.get("max_risk_fraction")))
        try:
            fraction_f = float(fraction)
        except (TypeError, ValueError):
            fraction_f = None
        if fraction_f is None:
            legs["orchestrator"] = "no_fraction"
            warnings.append(
                "The request carried no usable `fraction`, so the live risk budget is unchanged. "
                f"Keys seen: {sorted(body)}."
            )
        else:
            try:
                await orch.set_max_risk(fraction_f)
                # Read back, because `{"override": body}` was the request quoted at its sender.
                enforced = getattr(orch, "max_risk_fraction", None)
                if enforced is None:
                    getter = getattr(orch, "get_max_risk", None)
                    enforced = getter() if callable(getter) else None
                legs["orchestrator"] = "applied"
            except Exception as exc:
                legs["orchestrator"] = f"failed: {exc.__class__.__name__}"
                warnings.append(f"The live risk budget could not be changed: {safe_error(exc)}")
                logger.error("max_risk_override: orchestrator apply FAILED: %s", exc, exc_info=True)
    elif orch is not None:
        legs["orchestrator"] = "no_set_max_risk"
        warnings.append(
            "No live risk manager is wired: the orchestrator exposes no `set_max_risk`, so the "
            "live budget is unchanged."
        )
    else:
        # `_resolve_orchestrator` said why there is no orchestrator ("unavailable"), or the caller
        # said the leg is not part of this call's contract ("skipped"). Either way the payload must
        # carry the leg it was given: a response that omits it reads as "nothing to report", which
        # is how a swallowed import failure used to look like a clean write.
        legs["orchestrator"] = leg

    # `ex` follows the grant's own expiry. A Redis TTL shorter than `expires_at` silently turns a
    # four-hour grant into a one-hour grant, and the two halves of the platform would then disagree
    # about the risk posture at the moment an operator least expects it.
    legs["state"] = _write_state(
        rc,
        "superadmin:nuclear:risk_override",
        override,
        control="max_risk_override",
        ex=max(60, int((expires_at - _utcnow()).total_seconds())),
    )
    if legs["state"] != "written":
        warnings.append("The override could not be stored, so it will not survive a restart of this pod.")
    if legs.get("orchestrator") not in ("applied", "skipped"):
        # This warning is about the *orchestrator's* budget only. Whether the stored grant changes the
        # per-position cap is said separately below, on every path (it does not: owner decision
        # 2026-11-29). "skipped" is excluded because nothing was attempted: telling an operator the
        # budget was not changed would be a claim about a leg this call never exercised.
        warnings.append(
            "The orchestrator's live risk budget was not changed, so anything that consults the "
            "orchestrator keeps the previous budget."
        )
    # Said on every path that stored a grant, success included: the trade path does not read it.
    warnings.append(
        "The stored grant does not change the per-position cap: by owner decision (2026-11-29) "
        "`risk/manager.py` sizes and modifies against the configured ceiling whatever is stored."
    )

    _append_nuclear_log("RISK_OVERRIDE", {"requested": body, "legs": legs, "max_risk": enforced}, user.sub)
    _log_superadmin_action(user, "nuclear_risk_override", {"requested": body, "legs": legs})

    return {
        # `ok` answers one question: did the legs this call owned all happen? The write is always
        # in the contract; the orchestrator leg is in it whenever the call attempted it. So
        # "applied" and "skipped" (the caller said that leg was not this route's to exercise) can
        # accompany a success, while "no_set_max_risk", "no_fraction", "failed: *" and
        # "unavailable" cannot — each of those is an attempt that did not land, and calling it a
        # success is the defect this file was written against. `stored` and `enforced_live` say
        # which half you mean, so tightening `ok` never hides the fact that the grant was written.
        "ok": legs.get("state") == "written" and legs.get("orchestrator") in ("applied", "skipped"),
        "override": override,
        "max_risk_applied": enforced,
        "stored": legs.get("state") == "written",
        "enforced_live": legs.get("orchestrator") == "applied",
        # Two different things, both worth saying: whether the orchestrator moved, and whether the
        # trade path will honour the grant. `ok` is now the write, because that is the leg this
        # route is responsible for; a stored-but-unconfirmed orchestrator change is a warning, not
        # a success or a failure of the store.
        # Neither is true since the owner decision of 2026-11-29: the grant is stored and reported,
        # and the trade path sizes against the configured ceiling. `requested_cap_pct` is what the
        # grant asked for, resolved the way the resolver reads it.
        "read_at_trade_time": False,
        "trade_path_cap_pct": None,
        "requested_cap_pct": trade_cap,
        "expires_at": override["expires_at"],
        "window_hours": _RISK_OVERRIDE_MAX_HOURS if requested_hours is None else hours,
        "legs": legs,
        "warnings": warnings,
    }


@router.get("/nuclear/log")
async def get_nuclear_log(
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    log: list[dict] = []
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get(_NUCLEAR_LOG_KEY)
            if raw:
                log = json.loads(raw)
    except Exception:  # nosec B110  # noqa: S110
        pass
    return {"log": log, "total": len(log)}
