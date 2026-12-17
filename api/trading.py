# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Trading API Router

All state-mutating endpoints (order placement, position close, emergency-stop)
require a valid JWT bearer token with at minimum the "trader" role.
Read-only endpoints (prices, OHLCV, account, brain-state) require any
authenticated user ("user" role or higher).

Auth is enforced via Depends(require_role(...)) from api.auth.
"""

import asyncio
import csv
import hashlib
import io
import importlib
import json as _json
import logging

from api.error_details import unavailable_read
import math
import os
import time
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache

UTC = timezone.utc
from pathlib import Path as _Path
from collections.abc import Awaitable, Callable
from types import SimpleNamespace as _SimpleNamespace
from typing import Annotated, Any, cast

# Imported only under the underscored alias. It used to be imported under both
# names, and `get_account` assigns `margin_level` locally, which silently turned
# every bare read in that function into an unbound local — a guaranteed 500 on
# the paper branch. Keeping one name means the shadow cannot be reintroduced by
# accident, and ruff's F811 now catches it if anyone tries.
from core.account_metrics import margin_level as _margin_level
from core.safety_kernel import SafetyAdmissionKernel, SafetyAdmissionRequest, TradingMode
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from core import idempotency as _idem
from pydantic import BaseModel, Field, field_validator

from api.auth import (
    TokenPayload,
    get_current_user,
    require_kyc,
    require_role,
    validate_order_quantity,
    validate_order_symbol,
)
from persistence.risk_decision_store import (
    PreTradeDecisionLedger,
    RiskDecisionStorageUnavailable,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/trading", tags=["Trading"])

#: The pre-trade decision ledger (F-77). Built once per process from
#: ``HOPEFX_RISK_DECISIONS``; the gates run before anything is persisted, so the
#: handle is lazy rather than an import-time side effect.
_RISK_DECISIONS: PreTradeDecisionLedger | None = None


def risk_decision_ledger() -> PreTradeDecisionLedger:
    """The decision ledger, built once per process from the environment."""
    global _RISK_DECISIONS
    if _RISK_DECISIONS is None:
        _RISK_DECISIONS = PreTradeDecisionLedger.from_env()
    return _RISK_DECISIONS


def reset_risk_decision_ledger() -> None:
    """Drop the process-wide handle. Tests use this; production builds once."""
    global _RISK_DECISIONS
    _RISK_DECISIONS = None


def _gate_reason(value: Any) -> str:
    """The reason a gate reported, or an empty string. Never invented.

    The gates answer in three shapes — a bare string, a ``(allowed, reason)``
    pair, or a payload with a reason field — and all three are read here rather
    than converted into a message of our own.
    """
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (tuple, list)) and len(value) >= 2 and isinstance(value[1], str):
        return value[1].strip()
    if isinstance(value, dict):
        for key in ("reason", "message", "detail"):
            raw = value.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
    return ""


def _run_gate(gates: list[dict[str, Any]], gate: str, call: Callable[[], Any]) -> Any:
    """Run one synchronous pre-trade gate, recording what it decided.

    A refusal is recorded *before* it propagates: the record has to survive the
    exception, because a refusal is the case somebody asks about afterwards. The
    reason for a refusal is the exception's own detail — the words the caller
    received — rather than a rephrasing of them.
    """
    try:
        result = call()
    except HTTPException as exc:
        gates.append({"gate": gate, "decision": "refuse", "reason": str(exc.detail)[:500]})
        raise
    gates.append({"gate": gate, "decision": "permit", "reason": _gate_reason(result)})
    return result


async def _run_gate_async(gates: list[dict[str, Any]], gate: str, awaitable_call: Callable[[], Awaitable[Any]]) -> Any:
    """``_run_gate`` for the async gates. Same recording, same propagation."""
    try:
        result = await awaitable_call()
    except HTTPException as exc:
        gates.append({"gate": gate, "decision": "refuse", "reason": str(exc.detail)[:500]})
        raise
    gates.append({"gate": gate, "decision": "permit", "reason": _gate_reason(result)})
    return result


def _record_decision(
    user_id: str,
    order: "OrderRequest",
    gates: list[dict[str, Any]],
    *,
    outcome: str,
    refused_by: str | None = None,
    request_ref: str | None = None,
) -> str:
    """Write one gate run to the ledger. Returns the decision id.

    Raises ``RiskDecisionStorageUnavailable`` rather than swallowing: the caller
    decides what an unrecordable decision means, and on the permit path it means
    the order does not proceed.
    """
    record = risk_decision_ledger().record(
        user_ref=user_id,
        order=order.model_dump(),
        gates=gates,
        outcome=outcome,
        refused_by=refused_by,
        request_ref=request_ref,
    )
    return str(record["decision_id"])


def _refusing_gate(gates: list[dict[str, Any]]) -> str | None:
    """The gate that refused, by name, from the record itself."""
    for gate in reversed(gates):
        if gate.get("decision") == "refuse":
            return str(gate.get("gate") or "") or None
    return None


def _record_refusal(user_id: str, order: "OrderRequest", gates: list[dict[str, Any]], request_ref: str | None) -> str:
    """Write a refused run. Returns its decision id, or "" if it could not be written.

    Two things this deliberately does **not** do. It does not turn a failure to
    record into a different answer for the caller: the order is refused either
    way, and replacing a named 403 with a 500 about the ledger would hide the
    reason the person needs. And it does not invent a gate: if the sequence
    refused without naming one, the record says exactly that rather than
    attributing the refusal to whichever gate ran last.
    """
    working = list(gates)
    refused_by = _refusing_gate(working)
    if refused_by is None:
        working.append(
            {
                "gate": "pre_trade_sequence",
                "decision": "refuse",
                "reason": "the pre-trade sequence refused the order without naming a gate",
            }
        )
        refused_by = "pre_trade_sequence"
    try:
        return _record_decision(
            user_id,
            order,
            working,
            outcome="refused",
            refused_by=refused_by,
            request_ref=request_ref,
        )
    except RiskDecisionStorageUnavailable:
        logger.exception(
            "the refusal of %s %s for user %s could not be written to the decision ledger",
            order.side,
            order.symbol,
            user_id,
        )
        return ""
    except ValueError:
        # A malformed gate record is a bug in the recorder, not in the gate.
        logger.exception("the refusal record for user %s was rejected by the ledger's own validation", user_id)
        return ""


def _with_decision_header(exc: HTTPException, decision_id: str) -> HTTPException:
    """Carry the decision id on the refusal the caller already receives.

    The order was refused, so there is no order id to look the decision up by —
    the id has to travel on the response or the record exists and is unreachable.
    When the ledger could not be written at all there is no id to carry, and no
    header is added: a header naming a decision that does not exist would be
    worse than its absence.
    """
    if not decision_id:
        return exc
    headers = dict(exc.headers or {})
    headers["X-Risk-Decision"] = decision_id
    exc.headers = headers
    return exc


# ---------------------------------------------------------------------------
# Kill switch guard
# Imported lazily so the trading router can be loaded without app.py being
# fully initialised (e.g. in tests).  The live instance is the module-level
# `kill_switch` singleton re-exported by app.py; tests can inject a replacement via
# the `_set_kill_switch` helper below.
# ---------------------------------------------------------------------------
_kill_switch_instance = None


def _set_kill_switch(ks: Any) -> None:
    """Inject a KillSwitch instance (used by tests and app startup)."""
    global _kill_switch_instance
    _kill_switch_instance = ks


def _get_kill_switch() -> Any | None:
    """Return the authoritative running singleton without importing the app."""
    global _kill_switch_instance
    if _kill_switch_instance is not None:
        return _kill_switch_instance
    try:
        from kill_switch import kill_switch as switch

        _kill_switch_instance = switch
        return switch
    except Exception as exc:
        logger.error("Kill switch singleton unavailable — orders must be refused: %s", exc)
        return None


def _check_synthetic_data_source(*, symbol: str, force_live: bool = False) -> None:
    """P0 — Block live order execution when the market data is synthetic.

    Synthetic data from the local price simulator must never authorize
    live trades. This is a server-side guard at the order-placement
    boundary — the frontend label is secondary protection.

    Reads the latest tick from the orchestrator and checks its
    ``is_synthetic`` provenance flag. If the tick is synthetic and
    live trading is enabled, the order is refused.

    ``force_live`` is set when the caller's account resolves to a broker that is not the
    paper broker, whatever the env says: env state can drift from what the account
    registry hands out, and the broker the order reaches is what decides.
    """
    import os

    live_trading = force_live or os.getenv("LIVE_TRADING_ENABLED", "false").lower() == "true"
    if not live_trading:
        return  # Paper trading mode — synthetic data is expected and safe  # healer: ignore — the guard that blocks synthetic data from live trading

    try:
        from data_layer.orchestrator import PROVENANCE_UNKNOWN, orchestrator

        tick = orchestrator.get_latest_tick(symbol)
        if force_live:
            # The order reaches a non-paper broker. Only a tick that PROVES it
            # came from a real feed authorises it: no tick, or a tick whose
            # provenance was not recorded, is refused, not waved through.
            if tick is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        f"Order refused: no market data for {symbol}, so its provenance cannot be "
                        "checked. Live execution requires authoritative (non-synthetic) prices."
                    ),
                )
            flag = getattr(tick, "is_synthetic", None)
            if not isinstance(flag, bool) or getattr(tick, "data_quality", None) == PROVENANCE_UNKNOWN:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        f"Order refused: the provenance of the market data for {symbol} is unknown "
                        "(it was not recorded). Live execution requires authoritative (non-synthetic) prices."
                    ),
                )
        # Env-only live flag on a paper account: unchanged — only a tick that
        # is PROVEN synthetic refuses; unknown provenance does not.
        if (
            tick is not None
            and getattr(tick, "is_synthetic", False) is True
            and getattr(tick, "data_quality", None) != PROVENANCE_UNKNOWN
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Order refused: market data for {symbol} is synthetic. "
                    "Live execution requires authoritative (non-synthetic) prices."
                ),
            )
    except HTTPException:
        raise
    except Exception as exc:
        # If we can't determine the data source, fail closed (safe)
        logger.error("Synthetic data check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — market data provenance check unavailable",
        ) from exc


def _check_kill_switch() -> None:
    """Refuse orders when the kill switch is active or cannot be read."""
    ks = _get_kill_switch()
    try:
        if ks is None:
            raise RuntimeError("kill switch unavailable")
        active = ks.is_active()
    except Exception as exc:
        logger.error("Kill switch check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — kill switch check unavailable",
        ) from exc
    if active:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Trading halted — kill switch active: {ks.reason}",
        )


def _check_trading_paused() -> None:
    """Raise HTTP 503 when an administrator has paused trading (soft halt).

    Pause state is set by the superadmin /engine/pause endpoint in the shared
    config store. This is a softer, easily-reversible halt distinct from the
    kill switch — but it must still block new order placement.

    **A store that cannot be read is a halt, not permission.** This used
    `config_store.get("engine_paused", "0")`, and `get()` swallows Redis and DB
    failures and returns its default, so an outage read as `"0"` and the order
    proceeded while the branch below that returns "pause state unavailable" was
    unreachable. It now asks for the value *and* whether anything answered
    (`ConfigStore.get_with_status`), and refuses when nothing did.
    """
    try:
        from core.config_store import config_store
    except Exception as exc:  # pragma: no cover - an import failure is still a refusal
        logger.error("Trading pause check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        ) from exc

    if config_store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — no shared pause store is configured",
        )

    try:
        value, readable = config_store.get_with_status("engine_paused")
    except Exception as exc:  # nosec B110 — an unavailable pause store is unsafe to treat as unpaused
        logger.error("Trading pause check unavailable — blocking order: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        ) from exc

    if not readable:
        logger.error("Trading pause check unavailable — blocking order: no store answered")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading halted — pause state unavailable",
        )
    if value is not None and str(value) == "1":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trading is paused by an administrator.",
        )


# ---------------------------------------------------------------------------
# Live deployment gates
#
# Hard blocks that must pass before any live order is accepted:
#
#   1. Sharpe gate — ml/saved_models/advanced_oos_meta.json must exist and
#      record gate_passed=True (requires ≥600 OOS trades).  Missing file is
#      treated as gate NOT passed (fail-closed).
#
#   2. CI model guard — if the meta file records that the model was trained
#      with HOPEFX_CI=1 (n_estimators=20, fast CI build), live orders are
#      blocked until the model is retrained with HOPEFX_CI=0 on full data.
#
#   3. Model evidence — ml.verify_model.verify() on the active artifact.
#
#   4. Cost stress — the active model must make money at 6 bps per trade
#      (ml.verify_model.live_cost_stress_failures, proposed ADR 0077).
#
# Paper broker orders are exempt. APP_ENV=test does not exempt a real broker.
# ---------------------------------------------------------------------------
_OOS_META_PATH = _Path(__file__).parent.parent / "ml" / "saved_models" / "advanced_oos_meta.json"
_deployment_gate_cache: dict = {}  # {path_mtime: result} — avoids re-reading on every order


def _read_oos_meta() -> dict:
    """Read advanced_oos_meta.json, returning {} on any error."""
    try:
        mtime = _OOS_META_PATH.stat().st_mtime
        if _deployment_gate_cache.get("mtime") == mtime:
            return _deployment_gate_cache["data"]
        data = _json.loads(_OOS_META_PATH.read_text())
        _deployment_gate_cache["mtime"] = mtime
        _deployment_gate_cache["data"] = data
        return data
    except Exception as _meta_exc:
        logger.debug("OOS meta read failed (%s) — treating as gate not passed", _meta_exc)
        return {}


def _check_live_deployment_gates(*, force_live: bool = False) -> None:
    """
    Block live orders until both deployment gates pass.

    Paper broker orders are exempt unless the resolved account is a real
    broker (force_live=True). APP_ENV=test never exempts a real broker.
    """
    broker_type = os.getenv("BROKER_TYPE", "paper").lower()
    if broker_type == "paper" and not force_live:
        return

    meta = _read_oos_meta()

    # Gate 1 — Sharpe gate
    sharpe_gate = meta.get("sharpe_gate", {})
    n = sharpe_gate.get("n_trades")
    se = sharpe_gate.get("se")
    # A flag alone is not measured trade evidence. OOS classification bars
    # (meta['oos_n']) cannot satisfy a trade-count requirement.
    try:
        n_measured = int(n) if n is not None else None
        se_measured = float(se) if se is not None else None
        if n_measured is not None and se_measured is not None:
            measured = True
            passed = bool(sharpe_gate.get("gate_passed", False)) and n_measured >= 600 and 0 <= se_measured <= 0.10
        else:
            measured = False
            passed = False
    except (ValueError, TypeError, OverflowError):
        measured = passed = False
    if not passed:
        target = sharpe_gate.get("target_n", 600)
        status_detail = f"have {n}, SE={se}" if measured else "trade count or SE unmeasured"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Live trading blocked — Sharpe gate not cleared. "
                f"Need ≥{target} OOS trades ({status_detail}). "
                "Run multi-symbol forward test and retrain before going live."
            ),
        )

    # Gate 2 — CI model guard
    if meta.get("ci_mode", False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Live trading blocked — model was trained with HOPEFX_CI=1 "
                "(n_estimators=20, fast CI build). Retrain with HOPEFX_CI=0 "
                "on full 50-year data before deploying to live."
            ),
        )

    # Claims in JSON do not prove a deployable model. Re-check active registry,
    # serving pointer, artifact digest and its complete realized trade evidence
    # on every real-broker order. Verification errors are hard blocks.
    try:
        from ml.verify_model import verify

        failures = verify()
    except Exception as exc:
        logger.warning("Live model verification unavailable: %s", exc)
        failures = [f"model verification unavailable: {exc}"]
    if failures:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live trading blocked — model evidence: " + "; ".join(failures),
        )

    # Pre-live cost stress (proposed ADR 0077, owner request 2026-12-13). Gate D
    # judges at the measured cost and only reports the 6 bps stress; a live order
    # additionally needs the active model to make money at 6 bps. A check that
    # cannot run blocks, exactly like the verification above.
    try:
        from ml.verify_model import live_cost_stress_failures

        stress_failures = live_cost_stress_failures()
    except Exception as exc:
        logger.warning("Live cost stress check unavailable: %s", exc)
        stress_failures = [f"cost stress check unavailable: {exc}"]
    if stress_failures:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Live trading blocked — 6 bps cost stress: " + "; ".join(stress_failures),
        )


# ---------------------------------------------------------------------------
# Authority Ladder gate — production financial actions require RESTRICTED
# authority with a valid, single-use approval token and 2FA verification.
# This connects the AuthorityGate model to the actual order execution path.
# ---------------------------------------------------------------------------


def _check_authority_ladder(user: Any, order: Any, *, force_live: bool = False) -> None:
    """
    Block production order execution unless the AuthorityGate permits it.

    Placing an order is a RESTRICTED-level action (production financial
    operation). It needs a server-verified second factor, then a single-use,
    unexpired approval token, issued by a different account for exactly this
    order (symbol, side, quantity) and for this caller, taken atomically from
    the approval store (``ai/authority/order_approval.py``).

    Paper broker orders are exempt — they are not production financial
    actions. This exemption is deliberate: paper trading is a simulation
    and does not move real money. The exemption follows the broker the account
    resolves to: ``force_live`` is set when that broker is not the paper broker,
    even if ``BROKER_TYPE`` still says paper.

    Raises HTTPException(403) when the authority gate refuses.
    """
    broker_type = os.getenv("BROKER_TYPE", "paper").lower()
    if broker_type == "paper" and not force_live:
        return  # paper orders are simulations, not production financial actions

    from ai.authority.ladder import AuthorityError
    from ai.authority.order_approval import authorize_live_order

    # Live money needs a PROVED second factor (owner decision 2026-12-06, Greptile P2 on PR 420).
    # `factor_policy_satisfied` is True for an account that never enrolled TOTP, which let a
    # stolen password satisfy this gate; here the raw claim is read instead. Paper orders returned
    # above, so they are unaffected. A missing claim reads as not proved (fail closed). Checked
    # before the token is touched, so a session without a proved factor does not spend it.
    _2fa_verified = bool(getattr(user, "two_factor_verified", False))
    if not _2fa_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Authority ladder refusal: live orders need a verified two-factor login. "
                "Enrol two-factor authentication in Settings and sign in with your code, then retry."
            ),
        )

    # The approval (2026-12-13). This used to build a fresh AuthorityGate here, whose
    # token table was always empty, so no token could ever pass, and the action it
    # checked named only the symbol. Now the token is taken atomically out of the same
    # store /api/nucleus/authority/approval writes, and must name this exact order
    # (symbol, side, quantity), this account as the placer, a DIFFERENT account as the
    # approver, the restricted level and an unexpired time (ai/authority/order_approval.py).
    # A refused token is already spent. The token itself is never logged or echoed.
    #
    # Or (2026-12-13, owner: "Build the queue") an approved request from the live-order
    # approval queue (ai/authority/live_order_queue.py): asked for by this account, approved
    # by a DIFFERENT account with a fresh TOTP code, for exactly this order, spent here once
    # whether or not it matches. Presenting both a token and a request is refused: one
    # order is authorised by one approval.
    approval_token = getattr(order, "approval_token", None) or ""
    approval_request_id = getattr(order, "approval_request_id", None) or ""
    try:
        if approval_token and approval_request_id:
            raise AuthorityError("send either an approval token or an approved request, not both")
        if approval_request_id:
            from ai.authority.live_order_queue import spend_for_order

            spend_for_order(
                approval_request_id,
                placer_id=str(getattr(user, "sub", "") or ""),
                symbol=getattr(order, "symbol", None),
                side=getattr(order, "side", None),
                quantity=getattr(order, "quantity", None),
            )
            return
        authorize_live_order(
            approval_token,
            placer_id=str(getattr(user, "sub", "") or ""),
            symbol=getattr(order, "symbol", None),
            side=getattr(order, "side", None),
            quantity=getattr(order, "quantity", None),
            consume=lambda token: _consume_order_approval(token, user),
        )
    except AuthorityError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Authority ladder refusal: {exc}",
        ) from exc


async def _check_manual_standing_limits(user: Any, order: Any, *, force_live: bool = False) -> None:
    """A manual live order must also fit the standing limits kept under ``manual``.

    Owner decision 2026-12-13: an approved live order (approved by a second person,
    or by the pinned owner under the solo-owner rule of ADR 0079 when its switch is on) still
    has to fit the same standing limits as the engine's orders
    (``ai/authority/engine_limits.py``). With no ``manual`` limits in force, a live
    order is refused. Paper orders and the switch off are unchanged. Checked before
    the approval is spent, so a refusal here does not use up the approval. The open
    position is read from the user's own account, today's P&L from the app's risk
    manager; anything unmeasured refuses.
    """
    broker_type = os.getenv("BROKER_TYPE", "paper").lower()
    if broker_type == "paper" and not force_live:
        return
    from core.live_order_gate import open_quantity_of, queue_on

    if not queue_on():
        return
    from ai.authority import engine_limits

    try:
        positions = await _user_broker_call(user.sub, "get_positions")
        held = open_quantity_of(positions, getattr(order, "symbol", None))
    except Exception as exc:  # unmeasured, which refuses
        logger.error("standing limits: positions unreadable for %s: %s", user.sub, exc)
        held = None
    risk_manager = getattr(app_state, "risk_manager", None) if app_state is not None else None
    try:
        daily_pnl = risk_manager.daily_pnl if risk_manager is not None else None
    except Exception as exc:  # unmeasured, which refuses
        logger.error("standing limits: daily P&L unreadable: %s", exc)
        daily_pnl = None
    reason = engine_limits.check(
        strategy="manual",
        symbol=getattr(order, "symbol", None),
        quantity=getattr(order, "quantity", None),
        open_quantity=held,
        daily_pnl=daily_pnl,
    )
    if reason is not None:
        logger.critical("LIVE MANUAL ORDER REFUSED by standing limits | user=%s reason=%s", user.sub, reason)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Standing limits refusal: {reason}",
        )


def _consume_order_approval(token: str, user: Any) -> dict | None:
    """Take one approval out of the shared approval store, atomically (single use).

    The store and its getdel are ``api.nucleus._consume_approval``'s, the same
    path ``/authority/execute`` spends tokens through, so a token cannot be spent
    once there and again here.
    """
    from api.nucleus import _consume_approval

    return _consume_approval(token, user)


# ---------------------------------------------------------------------------
# Per-user order rate limiting (sliding window, Redis-backed with in-memory fallback)
# Default: 10 orders per 60 seconds per authenticated user.
# Override via env: ORDER_RATE_LIMIT and ORDER_RATE_WINDOW.
# ---------------------------------------------------------------------------
_ORDER_RATE_LIMIT = int(os.getenv("ORDER_RATE_LIMIT", "10"))
_ORDER_RATE_WINDOW = int(os.getenv("ORDER_RATE_WINDOW", "60"))  # seconds
_order_rl_cache: dict = {}  # in-memory fallback: {user_id: [timestamps]}


def _get_redis_client() -> Any | None:
    """Return the process-wide synchronous Redis client from the central pool.

    Uses cache.redis_pool which manages a properly-sized ConnectionPool
    singleton with asyncio-safe locking.  Returns None when Redis is
    unavailable so callers can fall back to in-memory rate limiting.
    """
    try:
        from cache.redis_pool import get_sync_client

        return get_sync_client()
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("Trading API: Redis unavailable: %s — rate limiting will use in-memory fallback", exc)
        return None


def _reset_order_rl_cache() -> None:
    """Clear the in-memory rate-limit cache. Used by tests to prevent bleed."""
    _order_rl_cache.clear()


async def _order_rate_limit_dep(user: "TokenPayload" = Depends(require_kyc)) -> None:
    """FastAPI Depends() wrapper for order rate limiting.

    Wired directly onto the /orders and /order route decorators so the limit
    appears in OpenAPI docs and is enforced before the handler body runs.
    """
    _check_order_rate_limit(user.sub)


def _check_order_rate_limit(user_id: str) -> None:
    """Raise HTTP 429 if the user has exceeded the order rate limit.

    Uses the central Redis connection pool when available, falling back
    to an in-memory sliding-window when Redis is unreachable.
    """
    r = _get_redis_client()
    if r is not None:
        try:
            key = f"order_rl:{user_id}"
            now = time.time()
            pipe = r.pipeline()
            pipe.zremrangebyscore(key, 0, now - _ORDER_RATE_WINDOW)
            pipe.zadd(key, {str(now): now})
            pipe.zcard(key)
            pipe.expire(key, _ORDER_RATE_WINDOW + 1)
            results = pipe.execute()
            count = results[2]
            if count > _ORDER_RATE_LIMIT:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Order rate limit exceeded: max {_ORDER_RATE_LIMIT} orders per {_ORDER_RATE_WINDOW}s",
                    headers={"Retry-After": str(_ORDER_RATE_WINDOW)},
                )
            return
        except HTTPException:
            raise
        except Exception as _rl_exc:
            logger.warning("Redis rate-limit check failed (%s) — falling back to in-memory window", _rl_exc)

    # In-memory fallback (single-process only — does not share state across pods).
    now = time.time()
    timestamps = _order_rl_cache.get(user_id, [])
    timestamps = [t for t in timestamps if now - t < _ORDER_RATE_WINDOW]
    timestamps.append(now)
    _order_rl_cache[user_id] = timestamps
    if len(timestamps) > _ORDER_RATE_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Order rate limit exceeded: max {_ORDER_RATE_LIMIT} orders per {_ORDER_RATE_WINDOW}s",
            headers={"Retry-After": str(_ORDER_RATE_WINDOW)},
        ) from None


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------


class OrderRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    side: str = Field(..., pattern="^(buy|sell)$")
    quantity: float = Field(..., gt=0)
    order_type: str = Field("market", pattern="^(market|limit|stop|stop_limit|trailing_stop)$")
    price: float | None = Field(None, gt=0)
    stop_price: float | None = Field(None, gt=0, description="Trigger price for stop-limit orders")
    stop_loss: float | None = Field(None, gt=0, description="Stop-loss price (optional)")
    take_profit: float | None = Field(None, gt=0, description="Take-profit price (optional)")
    trailing_distance: float | None = Field(None, gt=0, description="Trailing stop distance in price units")
    comment: str | None = Field(None, max_length=128)
    # A live order's approval from a second person (ai/authority/order_approval.py).
    # Excluded from model_dump and repr, so it never reaches the decision ledger, the
    # idempotency record or a log line. Paper orders ignore it.
    approval_token: str | None = Field(None, max_length=256, exclude=True, repr=False)
    # Or the id of an approved request from the live-order approval queue
    # (ai/authority/live_order_queue.py). Not a secret: it only works for the account
    # that asked, with a proved second factor, for exactly the order it names.
    approval_request_id: str | None = Field(None, min_length=1, max_length=64, pattern=r"^[0-9a-f]{32}$")

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        return validate_order_symbol(v)

    @field_validator("quantity")
    @classmethod
    def _quantity(cls, v: float) -> float:
        return validate_order_quantity(v)


class ModifyPositionRequest(BaseModel):
    stop_loss: float | None = Field(None, gt=0)
    take_profit: float | None = Field(None, gt=0)
    trailing_stop: float | None = Field(None, gt=0, description="Trailing stop distance in price units")


class PartialCloseRequest(BaseModel):
    quantity: float = Field(..., gt=0, description="Lot size to close (must be < full position size)")


class ModifyOrderRequest(BaseModel):
    price: float | None = Field(None, gt=0)
    stop_price: float | None = Field(None, gt=0)
    quantity: float | None = Field(None, gt=0)
    stop_loss: float | None = Field(None, gt=0)
    take_profit: float | None = Field(None, gt=0)
    trailing_distance: float | None = Field(None, gt=0)


class DepthLevel(BaseModel):
    price: float
    size: float
    total: float = 0.0


class OrderBookResponse(BaseModel):
    symbol: str
    bids: list[DepthLevel]
    asks: list[DepthLevel]
    timestamp: float
    spread: float


class SymbolInfoResponse(BaseModel):
    symbol: str
    description: str
    category: str
    pip_size: float
    lot_size: float
    min_lot: float
    max_lot: float
    margin_rate: float
    swap_long: float | None = None
    swap_short: float | None = None
    trading_hours: str | None = None


class PositionResponse(BaseModel):
    id: str
    symbol: str
    side: str
    quantity: float
    # `size` mirrors `quantity` — the frontend Position type uses `size`
    size: float = 0.0
    entry_price: float
    current_price: float
    unrealized_pnl: float
    realized_pnl: float = 0.0
    # Extended fields for mobile app
    unrealized_pnl_pct: float = 0.0
    opened_at: str = ""
    stop_loss: float | None = None
    take_profit: float | None = None


class OrderResponse(BaseModel):
    """Broker acknowledgement, with measured fills only when confirmed."""

    status: str
    order_id: str
    reason: str | None = None
    filled_price: float | None = None
    filled_quantity: float | None = None
    # True only when a requested stop_loss/take_profit was actually placed with
    # the broker. Clients that collected a stop from a user MUST check this —
    # a filled order with stop_loss_placed=False is an UNPROTECTED position.
    # Null when no bracket was requested. See F151.
    stop_loss_placed: bool | None = None
    # Whether the BOOKS recorded the fill ("posted" / "unconfirmed") and whether
    # the position manager did ("recorded" / "closed" / "unresolved"), each with
    # its reason. `_record_fill` always computed these, but undeclared keys are
    # dropped by `response_model`, so no client ever saw a fill the ledger
    # refused or a position the platform did not record. Plain optional strings
    # on purpose: response validation runs AFTER the fill, and an unexpected
    # value must never turn a filled order into a 500.
    accounting_state: str | None = None
    accounting_error: str | None = None
    position_state: str | None = None
    position_error: str | None = None


class _BookStates(BaseModel):
    """The same two independent facts, for the close responses."""

    accounting_state: str | None = None
    accounting_error: str | None = None
    position_state: str | None = None
    position_error: str | None = None


class ClosePositionResponse(_BookStates):
    status: str
    position_id: str


class CloseAllResponse(_BookStates):
    status: str
    closed_positions: int
    # The positions the broker closed but the ledger did not record.
    accounting_unrecorded_positions: list[str] | None = None


class PriceQuote(BaseModel):
    bid: float
    ask: float
    last: float | None = None
    timestamp: float | None = None
    source: str = "unknown"
    market_live: bool = False
    paper_only: bool = False
    stale: bool = True
    age_s: float | None = None


class OHLCVBar(BaseModel):
    timestamp: float
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str | None = None
    historical_only: bool = False
    # True when the bar is known or suspected not to be a venue print (a tick-built
    # bar that took a synthetic or unproven tick). None when the source says nothing.
    is_synthetic: bool | None = None


# ---------------------------------------------------------------------------
# Module-level state (injected from app.py startup)
# ---------------------------------------------------------------------------

app_state: Any | None = None


def set_state(state: Any) -> None:
    global app_state
    app_state = state


# ---------------------------------------------------------------------------
# Async-compat broker call helper
# ---------------------------------------------------------------------------


async def _call_on(broker: Any, method_name: str, *args: Any, **kwargs: Any) -> Any:
    """Use the repository's one sync/async broker-call boundary."""
    from execution.broker_call import call_broker

    if broker is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised",
        )
    return await call_broker(getattr(broker, method_name), *args, **kwargs)


async def _broker_call(method_name: str, *args: Any, **kwargs: Any) -> Any:
    """Call a method on the **shared** process-wide broker.

    This is the deployment's own account — the autonomous engine's book. It is
    NOT any particular user's, so it must not back a request handler; use
    :func:`_user_broker_call` there. See ``core/account_registry.py`` and
    backlog T-01 for why: the shared engine nets every user's fills into one
    position per symbol.
    """
    if app_state is None or getattr(app_state, "broker", None) is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Shared broker unavailable",
        )
    return await _call_on(app_state.broker, method_name, *args, **kwargs)


def _execution_journal() -> Any:
    from finance.order_journal import get_execution_journal

    return get_execution_journal()


def _journal_write_order_intent(user_id: str, intent: dict[str, Any]) -> None:
    """Write-ahead record of an order intent before broker submission (P0-C).

    The REST order route submits through the broker adapter directly, which
    bypasses TradeExecutor._journal_intent. This mirrors the executor's
    write-ahead pattern so every execution route has the same durable
    guarantee: a crash between broker ack and position tracking leaves a
    recoverable intent record rather than an untracked live order.

    Best-effort on write failure for paper mode; for live mode the refusal
    is logged but the caller continues — the idempotency key and the broker's
    own reconciliation are the last lines of defence. A hard refusal here
    would need to be wired through the same fail-closed path as the executor.
    """
    # EXEC-004: the durable SQL write-ahead record, written and committed before
    # this function returns, so before the broker is asked. If it cannot be
    # written the order is refused: nothing has been sent yet.
    intent_id = str(intent.get("client_order_id") or intent.get("id") or "")
    try:
        payload = {k: v for k, v in intent.items() if k != "source"}
        payload["route_source"] = intent.get("source")
        _execution_journal().record_intent(intent_id, source="rest_order_route", user_id=user_id, **payload)
    except Exception as exc:
        logger.error("api.trading: durable order-intent journal write failed for %s: %s", intent_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Order not sent: its intent could not be recorded durably. Nothing was submitted.",
        ) from exc

    try:
        from execution.position_manager import position_manager as _pm

        store = getattr(_pm, "_redis_store", None)
        if store is None:
            logger.warning(
                "api.trading: no durable order-intent store — intent %s for user=%s "
                "will NOT be journalled. A crash between broker ack and position "
                "tracking leaves this order untracked.",
                intent.get("client_order_id"),
                user_id,
            )
            return
        # The store may be async (Redis) or sync (in-memory fallback).
        import inspect as _inspect

        save = getattr(store, "save_order", None)
        if save is None:
            return
        if _inspect.iscoroutinefunction(save):
            from core.task_handles import spawn

            # `spawn`, not `ensure_future`: the loop holds only a weak reference to a
            # task, so an unreferenced write could be collected before it finished,
            # and a failed one logged nothing here. This record is the only evidence
            # the order existed if the process dies before the position is tracked.
            spawn(save(intent), name=f"journal_intent_{intent.get('client_order_id')}")
        else:
            save(intent)
    except Exception as exc:
        logger.error(
            "api.trading: could not journal order intent %s for user=%s: %s",
            intent.get("client_order_id"),
            user_id,
            exc,
        )


async def _resolve_account(user_id: str) -> Any:
    """The account the request acts on, per ``core.account_registry``."""
    from core.account_registry import get_account_registry

    return await get_account_registry().resolve(user_id)


async def _account_is_live(user_id: str) -> bool:
    """True when this user's order would reach anything other than the paper broker.

    Decided from the broker the account registry resolves, not from ``BROKER_TYPE`` /
    ``LIVE_TRADING_ENABLED``: the env can say "paper" while resolution falls back to a
    shared live broker. An adapter that is not a ``PaperTradingBroker`` is live, and an
    account that cannot be resolved is treated as live (fail closed: the stricter gates
    run, and the order could not be placed without an account anyway).
    """
    from brokers.paper_trading import PaperTradingBroker

    try:
        resolution = await _resolve_account(user_id)
    except Exception as exc:
        logger.error("account resolution failed for %s — treating the order as live: %s", user_id, exc)
        return True
    # No broker on the resolution is not a paper broker: treated as live.
    return not isinstance(getattr(resolution, "broker", None), PaperTradingBroker)


async def _user_broker_call(user_id: str, method_name: str, *args: Any, **kwargs: Any) -> Any:
    """Call a broker method on *user_id*'s own account.

    Every request handler that touches positions, orders or balances goes
    through here. On a paper deployment this is an account belonging to that
    user alone; on a live single-account venue the registry hands back the
    shared broker and says so, and the deployment is genuinely single-account —
    ``GET /api/trading/account`` reports that in ``isolated`` so the caller is
    not misled about whose money it is looking at.
    """
    resolution = await _resolve_account(user_id)
    if method_name == "place_market_order":
        from brokers.paper_trading import PaperTradingBroker

        # The configured broker can say 'paper' while account resolution falls
        # back to a shared live broker. Check the effective object at the last
        # boundary before submission; an unknown adapter is treated as live.
        if not isinstance(resolution.broker, PaperTradingBroker):
            _check_live_deployment_gates(force_live=True)
    return await _call_on(resolution.broker, method_name, *args, **kwargs)


async def _admit_order_safety(order: "OrderRequest", user_id: str, idempotency_key: str | None) -> None:
    """Run the side-effect-free canonical admission kernel at the API boundary.

    Existing API-specific checks remain authoritative for configured account
    limits.  This adapter supplies the typed snapshot so every API alias has
    the same mode/freshness/quality/protection/reconciliation contract.
    """
    from brokers.paper_trading import PaperTradingBroker

    resolution = await _resolve_account(user_id)
    mode = TradingMode.PAPER if isinstance(resolution.broker, PaperTradingBroker) else TradingMode.LIVE
    reference_price = _order_reference_price(order.symbol)
    if resolution.isolated and hasattr(resolution.broker, "get_market_price"):
        try:
            reference_price = float(await _call_on(resolution.broker, "get_market_price", order.symbol))
        except Exception as exc:
            logger.warning("Safety kernel price proof unavailable: %s", exc)
            reference_price = 0.0
    notional = abs(float(order.quantity)) * reference_price
    ceiling = max(notional, 1.0) * 1_000_000.0
    now = time.time()
    decision = SafetyAdmissionKernel().admit(
        SafetyAdmissionRequest(
            symbol=order.symbol,
            side=order.side,
            quantity=float(order.quantity),
            mode=mode,
            evaluated_at=now,
            signal_at=now,
            freshness_ttl_seconds=5.0,
            quality_score=1.0 if mode is TradingMode.PAPER else None,
            quality_verified=mode is TradingMode.PAPER,
            notional=notional if reference_price > 0 else None,
            exposure_before=0.0,
            exposure_after=notional if reference_price > 0 else None,
            max_exposure=ceiling if reference_price > 0 else None,
            max_notional=ceiling if reference_price > 0 else None,
            approval_present=False,
            approval_scope=None,
            approval_bound=False,
            idempotency_key=idempotency_key,
            idempotency_seen=False,
            kill_switch_active=False,
            protective_orders_required=mode is TradingMode.LIVE,
            protective_orders_verified=mode is TradingMode.PAPER
            or (order.stop_loss is not None and order.take_profit is not None),
            reconciliation_verified=mode is TradingMode.PAPER,
        )
    )
    if not decision.allowed:
        logger.warning(
            "Order refused by canonical safety kernel: user=%s codes=%s details=%s",
            user_id,
            [code.value for code in decision.reason_codes],
            decision.details,
        )
        code = status.HTTP_503_SERVICE_UNAVAILABLE if mode is TradingMode.LIVE else status.HTTP_403_FORBIDDEN
        raise HTTPException(status_code=code, detail=f"Safety admission refused: {decision.reason}")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# place_order sub-functions
# Each function has a single responsibility and is ≤50 lines.
# Decomposed from the original 201-line monolith to reduce bug surface on
# the highest-risk code path (real order placement).
# ---------------------------------------------------------------------------


async def _validate_order(order: "OrderRequest", user_id: str) -> None:
    """
    Validate broker availability and prop-firm rules before touching risk.

    The prop-firm rules are evaluated against *this user's* account. Read from
    the shared engine they were checked against the deployment's combined book,
    so one user's drawdown could block another user's order — or, worse, let one
    through because somebody else's profit was covering the breach.

    Raises HTTP 503 if the broker is not ready.
    Raises HTTP 403 if prop-firm rules are violated.
    """
    if not app_state or (not app_state.broker and not (await _resolve_account(user_id)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Broker not initialised. The paper trading broker starts automatically "
                "on server startup — if this persists, check the server logs for "
                "startup errors (BROKER_TYPE env var defaults to 'paper')."
            ),
        )
    try:
        from brokers.prop_firms.guard import check_prop_firm_rules

        account_info = await _user_broker_call(user_id, "get_account_info")
        check_prop_firm_rules(account_info)
    except HTTPException:
        raise
    except Exception as pf_exc:
        logger.error(
            "Prop-firm guard error (blocking order for safety): %s",
            pf_exc,
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Prop-firm rule check unavailable — order rejected for safety",
        ) from pf_exc


@router.get("/risk-limits", summary="The limits the pre-trade gate actually enforces")
async def get_risk_limits(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Report this account's risk limits **as the server enforces them**, with current use.

    Why this endpoint exists: the order ticket could tell a trader what an order costs
    only *after* submitting it — the refusal came back as `403 Risk check failed: Size
    4250.00 exceeds maximum 2000.00`, i.e. the limits were visible only by tripping them.
    An institutional ticket shows the headroom before the button (B2.2 "limit utilisation"
    in this audit's baseline; measured 0 of 82 components at the time of writing). The
    figures here are read from the same objects the checks read — ``risk.manager.RiskConfig``
    and ``PreTradeGate`` — so the panel and the refusal cannot disagree.

    Honesty rules this route follows:

    * a limit that cannot be read is reported with ``"measured": false`` and ``"value": null``,
      never as a number that looks like a policy;
    * ``used`` is ``null`` when the quantity behind it is unknown (an unreadable position,
      a missing mark), never ``0``;
    * the *sources* are named, so a reader can see whether a limit came from the environment
      or from the dataclass default.

    The check list is ``PreTradeGate.check``'s own sequence, named in the order the gate
    runs it, so "what would refuse this order" is answerable before the order is placed.
    """
    from copy import deepcopy

    from risk.manager import RiskManager
    from risk.pre_trade_gate import GATE_CHECKS, _MAX_RISK_PCT_PER_TRADE

    def _limit(key: str, label: str, value: Any, unit: str, source: str, note: str = "") -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "value": value,
            "unit": unit,
            "source": source,
            "measured": value is not None,
            "note": note,
        }

    limits: list[dict[str, Any]] = []
    used: dict[str, Any] = {}

    config = None
    resolution = None
    diag: dict[str, Any] = {}
    try:
        resolution = await _resolve_account(user.sub)
        risk_manager = app_state.risk_manager if app_state else None
        diag["risk_manager"] = type(risk_manager).__name__ if risk_manager is not None else None
        # Does the object this endpoint read actually implement the size limit the
        # order will trip?  If not, say so rather than implying the numbers below
        # are the ones that will refuse the order.
        diag["enforces_size_limit"] = (
            callable(getattr(risk_manager, "can_open_position", None)) if risk_manager else False
        )
        if risk_manager is not None and isinstance(risk_manager, RiskManager):
            personal = getattr(resolution.broker, "_personal_risk_manager", None)
            if resolution.isolated and personal is not None:
                personal._config = deepcopy(risk_manager._config)
                risk_manager = personal
            config = getattr(risk_manager, "_config", None)
            used["halted"] = bool(getattr(risk_manager, "_halt", False))
            used["halt_reason"] = getattr(risk_manager, "_halt_reason", None) or None
            used["streak_halted"] = bool(getattr(risk_manager, "_streak_halted", False))
        if config is None:
            diag["note"] = (
                "The risk manager was not attached to the application state when this was read — "
                "that window exists in the first seconds after a restart, while components start. "
                "Its limits are reported as unmeasured rather than guessed."
            )
    except Exception as exc:  # pylint: disable=broad-exception-caught
        diag["error"] = f"{type(exc).__name__}: {exc}"
        logger.warning("risk-limits: risk manager unavailable: %s", exc)

    if config is not None:
        src = "risk.manager.RiskConfig (env or default)"
        limits.append(
            _limit(
                "max_position_size_pct",
                "Max position size",
                float(config.max_position_size_pct) * 100.0,
                "% of balance",
                src,
                "Per-position notional ceiling; the gate's position_size check refuses above it.",
            )
        )
        limits.append(
            _limit(
                "max_open_positions",
                "Max open positions",
                int(config.max_open_positions),
                "positions",
                src,
                "The gate's max_open_positions check refuses a new entry at or above it.",
            )
        )
        limits.append(
            _limit(
                "max_daily_loss_pct",
                "Max daily loss",
                float(config.max_daily_loss_pct) * 100.0,
                "% of balance",
                src,
                "The gate's daily_loss_limit check refuses new entries once the day's loss reaches it.",
            )
        )
        limits.append(
            _limit(
                "max_drawdown_pct",
                "Max drawdown",
                float(config.max_drawdown_pct) * 100.0,
                "% from peak",
                src,
                "The gate's max_drawdown check refuses new entries at or beyond it.",
            )
        )
        limits.append(
            _limit(
                "min_position_size_pct",
                "Min position size",
                float(config.min_position_size_pct) * 100.0,
                "% of balance",
                src,
            )
        )
    else:
        for key, label, unit in (
            ("max_position_size_pct", "Max position size", "% of balance"),
            ("max_open_positions", "Max open positions", "positions"),
            ("max_daily_loss_pct", "Max daily loss", "% of balance"),
            ("max_drawdown_pct", "Max drawdown", "% from peak"),
        ):
            limits.append(
                _limit(
                    key,
                    label,
                    None,
                    unit,
                    "unreadable",
                    "The risk manager was not reachable, so this limit is not shown.",
                )
            )

    limits.append(
        _limit(
            "risk_per_trade_cap",
            "Hard risk per trade",
            float(_MAX_RISK_PCT_PER_TRADE) * 100.0,
            "% of equity",
            "risk.pre_trade_gate._MAX_RISK_PCT_PER_TRADE",
            "The gate's risk_per_trade_cap check: (entry − stop) × quantity. Without a stop it treats the "
            "full notional as risk.",
        )
    )

    # ── current use ───────────────────────────────────────────────────────────
    # These are independent reads. A failed account read must not discard a good
    # positions read, and an unreadable positions list is NOT an empty book.
    account_info: Any = None
    positions: list[Any] | None = None
    try:
        account_info = await _user_broker_call(user.sub, "get_account_info")
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("risk-limits: account read unavailable: %s", type(exc).__name__)
        used["equity_note"] = "The broker account read failed — equity is unmeasured."
    try:
        raw_positions = await _user_broker_call(user.sub, "get_positions")
        if isinstance(raw_positions, (list, tuple)):
            positions = list(raw_positions)
        else:
            used["positions_note"] = "The broker did not return a positions list — the book is unmeasured."
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("risk-limits: positions read unavailable: %s", type(exc).__name__)
        used["positions_note"] = "The broker positions read failed — the book is unmeasured, not flat."

    def _field(obj: Any, name: str) -> Any:
        return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

    def _finite(value: Any) -> float | None:
        # Booleans are numbers in Python but not financial measurements. NaN,
        # infinity and overflow must not reach JSON or turn into a healthy bar.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            number = float(value)
        except (ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    equity = _finite(_field(account_info, "equity"))
    used["equity"] = equity
    if equity is None:
        used.setdefault("equity_note", "The broker did not report finite equity — balance is not substituted.")
    used["positions_known"] = positions is not None
    used["open_positions"] = len(positions) if positions is not None else None

    notionals: list[float] = []
    for pos in positions or []:
        mark = _finite(_field(pos, "current_price"))
        raw_qty = _field(pos, "quantity")
        qty = _finite(raw_qty if raw_qty is not None else _field(pos, "size"))
        if mark is not None and mark > 0 and qty is not None and qty != 0:
            notional = _finite(abs(qty * mark))
            if notional is not None:
                notionals.append(notional)

    measured = len(notionals)
    unmeasured = len(positions) - measured if positions is not None else None
    try:
        partial_gross = _finite(math.fsum(notionals)) if positions is not None else None
    except OverflowError:
        partial_gross = None
    # A partial sum remains addressable, with its denominator, but it is never
    # published as the book gross or the largest position in the whole book.
    complete = positions is not None and unmeasured == 0 and partial_gross is not None
    gross = partial_gross if complete else None
    used["gross_notional"] = round(gross, 2) if gross is not None else None
    used["measured_gross_notional"] = (
        round(partial_gross, 2) if partial_gross is not None and (measured or complete) else None
    )
    used["positions_measured"] = measured if positions is not None else None
    used["positions_unmeasured"] = unmeasured
    if positions is not None and not complete:
        used["positions_note"] = (
            f"{measured} of {len(positions)} positions have usable notionals; "
            "the whole-book gross, largest position and utilisation are unmeasured."
        )

    def _equity_pct(value: float | None) -> float | None:
        if value is None or equity is None or equity <= 0:
            return None
        return _finite(value / equity * 100.0)

    largest_pct = _equity_pct(max(notionals, default=0.0)) if complete else None
    used["largest_position_pct"] = round(largest_pct, 3) if largest_pct is not None else None

    # Display basis, not a new enforcement policy: paper margin here matches
    # /account. Missing inputs never produce zero; a confirmed empty list does.
    _bm_used, _ = await _broker_margin(user.sub)
    used["margin_used"] = round(_bm_used, 2) if _bm_used is not None else None
    used["margin_rate"] = None
    used["margin_basis"] = "as reported by the account's broker (paper: core.contract_spec) — unknown if not reported"
    risk_pct = _equity_pct(gross)
    used["open_risk_pct"] = round(risk_pct, 2) if risk_pct is not None else None
    used["open_risk_basis"] = "gross notional / equity — same basis as GET /api/trading/account"

    # The gate's own published sequence (`risk.pre_trade_gate.GATE_CHECKS`), which
    # `PreTradeGate.check` verifies it actually ran before it returns.  Reading the
    # constant instead of copying the names means this endpoint cannot describe a gate
    # that is not the one running: drift raises inside the gate and blocks the order.
    checks: list[str] = list(GATE_CHECKS)

    isolated = bool(resolution.isolated) if resolution is not None else None
    return {
        "limits": limits,
        "used": used,
        "checks": checks,
        "diagnostics": diag,
        "account": {
            "isolated": isolated,
            "source": (
                "account scope unavailable"
                if isolated is None
                else "per-user paper account"
                if isolated
                else "shared broker account"
            ),
        },
        "measured_at": datetime.now(UTC).isoformat(),
    }


def _order_reference_price(symbol: str) -> float:
    """Best-effort current price for pre-trade notional sizing.

    Returns 0.0 when no price is available; the caller refuses an order whose
    notional cannot be measured.
    """
    try:
        pe = getattr(app_state, "price_engine", None)
        if pe is not None and hasattr(pe, "get_last_price"):
            for sym in (symbol, _normalise_symbol(symbol)):
                tick = pe.get_last_price(sym)
                if tick is not None:
                    bid = float(getattr(tick, "bid", 0) or 0)
                    ask = float(getattr(tick, "ask", 0) or 0)
                    mid = (bid + ask) / 2 if (bid and ask) else (ask or bid)
                    if mid > 0:
                        return mid
        br = getattr(app_state, "broker", None)
        if br is not None and hasattr(br, "get_market_price"):
            p = float(br.get_market_price(symbol) or 0)
            if p > 0:
                return p
    except Exception:
        logger.debug("Order reference price lookup failed for %s", symbol)
    return 0.0


async def _risk_authority_for(resolution: Any, gates: list[dict[str, Any]]) -> Any:
    """The one ``RiskManager`` whose ceiling and latch decide this account's order questions.

    Extracted from ``_run_standard_risk_check`` — verbatim, including the refusal strings — so the
    submit gate and the modify gate cannot answer with two different authorities. Before this, the
    isolated-account swap to a per-broker manager and the halt check existed only inside the submit
    path, so a modify that consulted ``app_state.risk_manager`` would have consulted the *platform*
    manager while the position it edits was sized by the user's own. On a shared deployment that is
    the difference between measuring a trade against the account that will pay for it and measuring
    it against somebody else's ceiling.

    Records the halt decision in ``gates`` exactly as the submit path did, and raises the same 503
    (unavailable) / 403 (halted) the caller used to see.
    """
    if app_state is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Risk manager unavailable — order rejected for safety",
        )
    risk_manager = getattr(app_state, "risk_manager", None)
    if risk_manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Risk manager unavailable — order rejected for safety",
        )
    from copy import deepcopy

    from risk.manager import RiskManager

    if resolution.isolated and isinstance(risk_manager, RiskManager):
        if risk_manager._halt:
            gate_reason = f"Risk check failed: {risk_manager._halt_reason}"
            gates.append({"gate": "risk_manager_halt", "decision": "refuse", "reason": gate_reason})
            raise HTTPException(status_code=403, detail=gate_reason)
        broker = resolution.broker
        personal_risk = getattr(broker, "_personal_risk_manager", None)
        if personal_risk is None:
            personal_risk = RiskManager(
                config=deepcopy(risk_manager._config),
                initial_balance=broker.initial_balance,
                account_scope=str(getattr(resolution, "user_id", "") or "isolated-account"),
            )
            broker._personal_risk_manager = personal_risk
        personal_risk._config = deepcopy(risk_manager._config)
        # D2: the account's own halt is scoped to it (no global kill switch),
        # so it must be refused here, or it would refuse nothing.
        if personal_risk._halt:
            gate_reason = f"Risk check failed: account halted: {personal_risk._halt_reason}"
            gates.append({"gate": "risk_manager_halt", "decision": "refuse", "reason": gate_reason})
            raise HTTPException(status_code=403, detail=gate_reason)
        risk_manager = personal_risk
    gates.append({"gate": "risk_manager_halt", "decision": "permit", "reason": "the risk manager is not halted"})
    return risk_manager


# ── Portfolio volatility target (ADR 0072, D2) ──────────────────────────────
# Closed D1 bars per symbol, cached briefly so an order burst does not refetch.
_VOL_TARGET_BAR_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_VOL_TARGET_BAR_CACHE_S = 600.0


async def _vol_target_daily_bars(symbol: str) -> list[dict[str, Any]]:
    """Real daily bars for the volatility estimate: the approved export, else yfinance.

    The price engine is deliberately NOT a source here: its bars may be the paper
    simulation, and a simulated series is not a measured volatility. A stale
    export with no live source is returned as it is, and the layer refuses it as
    stale (XAUUSD has no yfinance ticker by design, so gold refuses until a fresh
    daily feed exists).
    """
    from risk import vol_target as _vt

    sym = _vt._norm_symbol(symbol)
    hit = _VOL_TARGET_BAR_CACHE.get(sym)
    if hit is not None and time.monotonic() - hit[0] < _VOL_TARGET_BAR_CACHE_S:
        return hit[1]
    bars = _bundled_history_bars(sym, "1d", 400)
    try:
        _vt.daily_closes(sym, bars, time.time())
        fresh = True
    except _vt.VolTargetRefusal:
        fresh = False
    if not fresh:
        try:
            live = await _yfinance_bars(sym, "1d", 400)
        except Exception as exc:  # an unreachable source leaves the export, which then refuses as stale
            logger.warning("vol_target: yfinance daily bars failed for %s: %s", sym, type(exc).__name__)
            live = []
        if live:
            bars = live
    _VOL_TARGET_BAR_CACHE[sym] = (time.monotonic(), bars)
    return bars


def _vol_target_book(positions: Any) -> list[Any]:
    """The account's open book as signed quantities and marks. Raises VolTargetRefusal."""
    from core.side import UnknownSideError, normalise_side
    from risk import vol_target as _vt

    book = []
    for p in positions or []:
        side = getattr(p, "side", None)
        try:
            sign = 1 if normalise_side(getattr(side, "value", side)) == "BUY" else -1
            qty = float(getattr(p, "quantity", 0) or 0)
            price = float(getattr(p, "current_price", 0) or 0)
        except (UnknownSideError, TypeError, ValueError) as exc:
            raise _vt.VolTargetRefusal("book_unmeasured") from exc
        book.append(_vt.BookPosition(str(getattr(p, "symbol", "")), sign * abs(qty), price))
    return book


async def _check_portfolio_vol_target(
    order: "OrderRequest", account_info: Any, positions: Any, ref_price: float, gates: list[dict[str, Any]]
) -> None:
    """D2: refuse with 409 and the largest allowed quantity; never shrink the user's order.

    Off unless ``VOL_TARGET_PAPER_ENABLED``. Reducing and closing orders pass.
    Anything unmeasured refuses (design s.4). The 409 is raised before the broker
    is asked, so ``place_order_for_user`` releases the Idempotency-Key.
    """
    from risk import vol_target as _vt

    if not _vt.enabled():
        return
    _vt.warn_if_live_looking()
    requested = Decimal(repr(float(order.quantity)))
    try:
        config = _vt.read_vol_target_config()
        book = _vol_target_book(positions)
        equity = account_info.get("equity") if hasattr(account_info, "get") else getattr(account_info, "equity", None)
        symbols = {_vt._norm_symbol(order.symbol)} | {_vt._norm_symbol(b.symbol) for b in book}
        bars = {s: await _vol_target_daily_bars(s) for s in sorted(symbols)}
        decision = _vt.evaluate_order(
            symbol=order.symbol,
            side=order.side,
            quantity=requested,
            price=ref_price,
            equity=float(equity) if equity is not None else float("nan"),
            book=book,
            bars_by_symbol=bars,
            config=config,
            now=time.time(),
        )
    except _vt.VolTargetRefusal as exc:
        decision = _vt.VolTargetDecision(requested, Decimal(0), reason=exc.reason)
    except Exception as exc:
        decision = _vt.VolTargetDecision(requested, Decimal(0), reason=f"vol_target:error:{type(exc).__name__}")
    _vt.record_outcome(decision)
    if decision.binding == "reducing" or decision.allowed_quantity >= requested:
        gates.append(
            {
                "gate": "portfolio_vol_target",
                "decision": "permit",
                "reason": "reducing order" if decision.binding == "reducing" else "within the portfolio vol target",
            }
        )
        return
    why = decision.reason or f"vol_target:{decision.binding}"
    allowed = str(decision.allowed_quantity)
    message = (
        f"The order exceeds the portfolio volatility target ({why}). "
        f"The largest quantity allowed now is {allowed}; your quantity was not changed."
    )
    gates.append({"gate": "portfolio_vol_target", "decision": "refuse", "reason": message})
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "vol_target_exceeded",
            "message": message,
            "max_allowed_quantity": allowed,
            "requested_quantity": str(requested),
            "binding": decision.binding,
            "reason": why,
            "sigma_target": decision.sigma_target,
            "position_budget": decision.position_budget,
        },
    )


async def _run_standard_risk_check(
    order: "OrderRequest", user_id: str, gates: list[dict[str, Any]] | None = None
) -> None:
    """
    Run RiskManager.assess_risk() against current account state, then validate
    the pending order's notional against the per-position size / margin limit.

    Raises HTTP 403 when risk limits are breached.
    Raises HTTP 503 when the check itself fails (fail-safe: block the order).

    Each decision point appends to ``gates`` (F-77) so the run can be read back:
    the halt flag, the aggregate account check and the order-level size gate are
    three different questions and are recorded as three.
    """
    gates = gates if gates is not None else []
    try:
        account_info = await _user_broker_call(user_id, "get_account_info")
        positions = await _user_broker_call(user_id, "get_positions")
        resolution = await _resolve_account(user_id)
        if not resolution.isolated:
            try:
                from execution.unreconciled_fills import (
                    UnreconciledFillBlocked,
                    UnreconciledFillStoreUnavailable,
                    ensure_symbol_unblocked,
                )

                ensure_symbol_unblocked(order.symbol)
            except UnreconciledFillBlocked as exc:
                gates.append({"gate": "unreconciled_fill", "decision": "refuse", "reason": str(exc)})
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
            except UnreconciledFillStoreUnavailable as exc:
                gates.append({"gate": "unreconciled_fill", "decision": "refuse", "reason": str(exc)})
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
            gates.append(
                {
                    "gate": "unreconciled_fill",
                    "decision": "permit",
                    "reason": "shared store reports no unresolved fill for symbol",
                }
            )
        # The halt check and the isolated-account swap live in `_risk_authority_for`, shared with
        # the modify gate, so the two cannot consult different managers for one account.
        risk_manager = await _risk_authority_for(resolution, gates)
        positions_dicts = [
            {
                "symbol": p.symbol,
                "quantity": p.quantity,
                "current_price": getattr(p, "current_price", 0),
            }
            for p in positions
        ]
        assessment = risk_manager.assess_risk(account_info, positions_dicts)
        if not assessment.can_trade:
            reason = getattr(assessment, "reason", None) or getattr(assessment, "messages", ["risk_check_failed"])
            reason_str = "; ".join(reason) if isinstance(reason, list) else str(reason)
            logger.warning("Order blocked by risk manager: user=%s reason=%s", user_id, reason_str)
            gates.append(
                {"gate": "account_risk_assessment", "decision": "refuse", "reason": f"Risk check failed: {reason_str}"}
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"Risk check failed: {reason_str}"
            ) from None
        gates.append(
            {
                "gate": "account_risk_assessment",
                "decision": "permit",
                "reason": _gate_reason(getattr(assessment, "reason", None)) or "the account passed the aggregate check",
            }
        )

        # Order-level size / margin gate. assess_risk() above only checks
        # AGGREGATE account health — it never sees the pending order, so a single
        # oversized order (e.g. 90 lots on a small account) would otherwise pass.
        # Validate the new order's notional against the per-position size limit
        # (equity * max_position_size_pct), open-position count, daily-loss and
        # drawdown caps via RiskManager.can_open_position().
        ref_price = _order_reference_price(order.symbol)
        if resolution.isolated and hasattr(resolution.broker, "get_market_price"):
            ref_price = float(await _call_on(resolution.broker, "get_market_price", order.symbol))
        if math.isfinite(ref_price) and ref_price > 0:
            notional = abs(order.quantity) * ref_price
            ok, size_reason = risk_manager.can_open_position(notional)
            if not ok:
                logger.warning(
                    "Order blocked by position-size gate: user=%s symbol=%s notional=%.2f reason=%s",
                    user_id,
                    order.symbol,
                    notional,
                    size_reason,
                )
                gates.append(
                    {"gate": "position_size_gate", "decision": "refuse", "reason": f"Risk check failed: {size_reason}"}
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Risk check failed: {size_reason}",
                ) from None
            gates.append(
                {
                    "gate": "position_size_gate",
                    "decision": "permit",
                    "reason": f"notional {notional:.2f} is within the per-position limit",
                }
            )
            # After the size gate, so an existing 403 still wins (design s.9, D2).
            await _check_portfolio_vol_target(order, account_info, positions, ref_price, gates)
        else:
            gates.append(
                {
                    "gate": "position_size_gate",
                    "decision": "refuse",
                    "reason": "Reference price unavailable — position risk cannot be verified",
                }
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Reference price unavailable — position risk cannot be verified",
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Risk check error (blocking order for safety): user=%s %s", user_id, exc)
        gates.append(
            {
                "gate": "account_risk_assessment",
                "decision": "refuse",
                "reason": "Risk check unavailable — order rejected for safety",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Risk check unavailable — order rejected for safety",
        ) from exc


async def _run_cvar_gate(user_id: str, gates: list[dict[str, Any]] | None = None) -> None:
    """
    Run the CVaR pre-trade gate.

    Raises HTTP 403 when the CVaR limit is breached.
    Raises HTTP 503 when the check itself fails (fail-safe: block the order).
    """
    gates = gates if gates is not None else []
    try:
        if app_state is None or getattr(app_state, "risk_manager", None) is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="CVaR risk check unavailable — order rejected for safety",
            )
        allowed, reason = app_state.risk_manager.check_cvar_pre_trade()
        if not allowed:
            logger.warning("Order blocked by CVaR gate: user=%s reason=%s", user_id, reason)
            gates.append({"gate": "cvar_pre_trade", "decision": "refuse", "reason": f"CVaR limit breached: {reason}"})
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"CVaR limit breached: {reason}")
        logger.debug("CVaR pre-trade gate passed: user=%s %s", user_id, reason)
        gates.append({"gate": "cvar_pre_trade", "decision": "permit", "reason": str(reason or "").strip()})
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("CVaR pre-trade check error (blocking order for safety): user=%s %s", user_id, exc)
        gates.append(
            {
                "gate": "cvar_pre_trade",
                "decision": "refuse",
                "reason": "CVaR risk check unavailable — order rejected for safety",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CVaR risk check unavailable — order rejected for safety",
        ) from exc


async def _apply_risk_checks(order: "OrderRequest", user_id: str, gates: list[dict[str, Any]] | None = None) -> None:
    """
    Run all pre-trade risk gates in sequence.

    Gate 1: RiskManager.assess_risk() — drawdown, daily loss, open positions.
    Gate 2: CVaR pre-trade gate — tail-risk limit.

    Both gates run independently so a CVaR breach always blocks even when
    the standard risk check passes. Each gate appends its own outcome to
    ``gates`` (F-77) so the decision can be read back after the response.
    """
    gates = gates if gates is not None else []
    if app_state is None or getattr(app_state, "risk_manager", None) is None:
        gates.append(
            {
                "gate": "risk_manager_available",
                "decision": "refuse",
                "reason": "Risk manager unavailable — order rejected for safety",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Risk manager unavailable — order rejected for safety",
        )
    gates.append({"gate": "risk_manager_available", "decision": "permit", "reason": "the risk manager is present"})
    await _run_standard_risk_check(order, user_id, gates=gates)
    await _run_cvar_gate(user_id, gates=gates)


def _log_compliance(order: "OrderRequest", user_id: str) -> None:
    """Write the pre-execution compliance audit record. Non-blocking on error."""
    if app_state is None or getattr(app_state, "compliance_manager", None) is None:
        return
    try:
        app_state.compliance_manager.log_trade(
            user_id=user_id,
            trade_data={
                "symbol": order.symbol,
                "side": order.side,
                "quantity": order.quantity,
                "order_type": order.order_type,
            },
        )
    except Exception as comp_exc:
        logger.error("Compliance log error: %s", comp_exc)


def _stale_price_error() -> type[BaseException]:
    """The paper broker's typed refusal, imported lazily.

    `api/trading.py` imports broker classes inside functions throughout (see
    `_resolve_account`), so the module does not pull the broker package in at
    import time. Returns a private sentinel class when the broker cannot be
    imported, so the `except` clause below stays a real clause rather than a
    syntax error while never matching anything.
    """
    try:
        from brokers.paper_trading import StalePriceError

        return StalePriceError
    except Exception:  # pragma: no cover - import-environment dependent

        class _NoStalePriceError(Exception):
            """Never raised: the broker module is unavailable in this process."""

        return _NoStalePriceError


_StalePriceError = _stale_price_error()


def _price_refusal_code(exc: BaseException) -> str:
    """The refusal code for a not-executed paper refusal (a ``StalePriceError``).

    ``conversion_rate_unavailable`` for a cross pair with no live USD rate,
    ``margin_unmeasured`` for new risk while a held position's margin is
    unmeasured, else ``stale_price``.
    """
    name = type(exc).__name__
    if name == "ConversionRateUnavailable":
        return "conversion_rate_unavailable"
    if name == "MarginUnmeasured":
        return "margin_unmeasured"
    return "stale_price"


class OrderOutcomeUnknown(HTTPException):
    """The broker was asked to place an order and we cannot say whether it exists.

    Distinct from every other ``HTTPException`` on the order path, which is a
    refusal raised BEFORE the venue was asked and therefore proves nothing was
    submitted. This one must keep the idempotency key reserved and block a
    replacement order (HFX-EXEC-005); a 502, not a 4xx, because it is not the
    client's request that was wrong.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)


#: The OANDA adapters keep the first 32 characters of a client order id
#: (``clientExtensions.id``), so the id the route sends must fit in 32 or the
#: venue would hold a different string from the one the journal records.
_VENUE_CLIENT_ORDER_ID_PREFIX = "hopefx-"
_VENUE_CLIENT_ORDER_ID_HEX = 24


def _venue_client_order_id(user_sub: str, idempotency_key: str | None) -> str:
    """The client order id sent to the broker for one order: at most 32 characters.

    With an Idempotency-Key it is derived from (user, key), so it is stable for
    that request and an operator can recompute it; the user is part of the hash
    because a live venue is one shared account, where two users' identical keys
    must not name the same order. Without a key it is random, one per order.
    The raw key is not sent: the header allows 200 characters and the adapters
    keep 32.
    """
    if idempotency_key:
        digest = hashlib.sha256(f"{user_sub}\x00{idempotency_key}".encode()).hexdigest()
    else:
        digest = _uuid.uuid4().hex
    return _VENUE_CLIENT_ORDER_ID_PREFIX + digest[:_VENUE_CLIENT_ORDER_ID_HEX]


async def _route_to_broker(order: "OrderRequest", user_id: str, *, client_order_id: str | None = None) -> Any:
    """
    Submit the order to the broker and return the fill result.

    *client_order_id*, when given, is passed to ``place_market_order`` so the
    venue holds the id the route journals (OANDA: ``clientExtensions.id``) and an
    ambiguous outcome can be looked up by it. Every ``place_market_order`` in
    ``brokers/`` accepts it (named or through ``**kwargs``).

    Raises HTTP 409 when the broker refuses because it has no current price for
    the symbol (`error: stale_price`), and HTTP 400 on an unexpected error.
    """
    if order.order_type != "market":
        raise HTTPException(
            status_code=422,
            detail="This order route supports market orders only; use the advanced-order route for pending orders.",
        )
    try:
        kwargs: dict[str, Any] = {}
        if order.stop_loss is not None:
            kwargs["stop_loss"] = order.stop_loss
        if order.take_profit is not None:
            kwargs["take_profit"] = order.take_profit
        if client_order_id is not None:
            kwargs["client_order_id"] = client_order_id
        result = await _user_broker_call(
            user_id,
            "place_market_order",
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            **kwargs,
        )
        # A stop the broker never received must not be reported as accepted.
        # brokers/base.py cannot attach brackets at market entry for adapters
        # without bracket support, so it flags the discard here rather than
        # letting the caller believe the position is protected. See F151.
        if getattr(result, "brackets_requested", False) and not getattr(result, "brackets_applied", True):
            logger.error(
                "Order %s filled but its stop_loss/take_profit was NOT placed with the "
                "broker — position is UNPROTECTED (symbol=%s user=%s)",
                getattr(result, "order_id", "?"),
                order.symbol,
                user_id,
            )
        return result
    except HTTPException:
        raise
    except _StalePriceError as exc:
        # A designed refusal, not a fault: the broker has no current price for
        # this symbol and declined to fill at a stale or seeded one. This used
        # to be swallowed by the generic handler below, which answered
        # `400 {"detail": "Order submission failed — check server logs"}` —
        # discarding both the reason and the remedy, and sending the operator to
        # the log file for a decision the platform had already made. `/api/trading/ohlcv`
        # in this same module has always answered this way (`ohlcv_unavailable`,
        # naming what would work); orders now match it. The generic handler keeps
        # the "check server logs" shape for genuinely unexpected faults, where
        # that is the truthful message.
        if type(exc).__name__ == "ContractSpecMissing":
            # The instrument has no contract-spec row: no lot, fee or margin basis,
            # so the paper broker refused before filling (Codex P2, PR #434).
            logger.warning("Order refused: no contract spec for %s (user=%s)", order.symbol, user_id)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "no_contract_spec", "message": str(exc), "symbol": order.symbol},
            ) from None
        logger.warning("Order refused: %s for %s (user=%s)", _price_refusal_code(exc), order.symbol, user_id)
        if _price_refusal_code(exc) == "margin_unmeasured":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "margin_unmeasured",
                    "message": str(exc),
                    "symbol": order.symbol,
                    "remedy": ["Close or reduce the positions named, then resubmit; nothing was filled."],
                },
            ) from None
        if _price_refusal_code(exc) == "conversion_rate_unavailable":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "conversion_rate_unavailable",
                    "message": str(exc),
                    "symbol": order.symbol,
                    "remedy": [
                        "Wait for a live quote on the USD pair of this cross's quote currency "
                        "(e.g. USDJPY for EURJPY), then resubmit; nothing was filled.",
                    ],
                },
            ) from None
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "stale_price",
                "message": str(exc),
                "symbol": order.symbol,
                "remedy": [
                    f"Connect a live data feed and wait for a tick on {order.symbol}, "
                    "then resubmit; the fill will use the feed's price.",
                    "Or set PAPER_RAISE_ON_STALE=false to allow offline/static-price "
                    "demo fills, whose P&L cannot validate performance.",
                ],
            },
        ) from None
    except Exception:
        logger.exception("Broker order submission failed")
        try:
            from core.metrics import ORDERS_TOTAL

            ORDERS_TOTAL.labels(symbol=order.symbol, side=order.side, status="error").inc()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)
        raise OrderOutcomeUnknown(
            detail=(
                "Order submission failed — check server logs. The broker was asked, so the order's "
                "outcome is unknown: do not resubmit it, with this Idempotency-Key or a new one, "
                "until its status has been checked."
            ),
        ) from None


async def _broadcast_fill_ws(order: "OrderRequest", result: Any, user_id: str) -> None:
    """Send the fill to the trader who placed it. Best-effort — logs on failure.

    This used ``broadcast("trades", …)``, so every fill — symbol, side, size and
    price — went to every subscriber of the trades channel. That is the reported
    behaviour in its most direct form: place an order and everyone else sees it
    appear. Fills go to their owner now.

    The legacy ``app_state.ws_manager`` fallback broadcast too and has no
    per-user send, so it is used only when there is genuinely no ws_live manager
    to route through, and it is logged when it happens.
    """
    trade_msg = {
        "type": "trade_fill",
        "data": {
            "symbol": order.symbol,
            "price": result.average_fill_price or 0.0,
            "quantity": order.quantity,
            "side": order.side,
            "trade_id": result.id,
        },
    }
    # Route through ws_live LiveConnectionManager (preferred — FastAPI WS).
    try:
        from api.ws_live import get_live_manager as _get_live_mgr

        await _get_live_mgr().send_to_user(user_id, "trades", trade_msg)
        return
    except Exception as exc:
        logger.debug("ws_live send_to_user failed, trying ws_manager: %s", exc)

    # Fallback: legacy WebSocketManager on app_state (websockets-based). It has
    # no per-user delivery, so the fill is dropped rather than shown to everyone.
    if app_state is None or getattr(app_state, "ws_manager", None) is None:
        return
    logger.warning(
        "Fill notification for user=%s not delivered: ws_live unavailable and the "
        "legacy ws_manager cannot address a single user.",
        user_id,
    )


def _send_fill_push(order: "OrderRequest", result: Any, user_id: str) -> None:
    """Send FCM push notification for the fill. Best-effort."""
    try:
        from mobile.push_notifications import push_manager

        push_manager.send_trade_filled(
            user_id=user_id,
            symbol=order.symbol,
            direction=order.side,
            price=result.average_fill_price or 0.0,
            lots=order.quantity,
        )
    except Exception as exc:
        logger.debug("FCM trade push skipped: %s", exc)


def _resolve_user_email(user_id: str) -> str:
    """Look up the authenticated user's email address from the DB."""
    try:
        from auth.service import AuthService
        from core.app_state import app_state

        session_factory = app_state.db_session_factory
        if session_factory is None:
            return ""
        db_user = AuthService(session_factory=session_factory).get_user_by_id(user_id)
        return getattr(db_user, "email", "") or ""
    except Exception as exc:
        logger.debug("Could not resolve user email for fill notification: %s", exc)
        return ""


def _send_fill_email(order: "OrderRequest", result: Any, user_id: str) -> None:
    """Send trade-fill email notification. Best-effort."""
    try:
        from notifications.email_triggers import send_trade_fill_email

        send_trade_fill_email(
            symbol=order.symbol,
            direction=order.side,
            quantity=order.quantity,
            fill_price=result.average_fill_price or 0.0,
            net_pnl=getattr(result, "pnl", None),
            commission=getattr(result, "commission", 0.0),
            to=_resolve_user_email(user_id),
        )
        logger.debug("Trade fill email queued: user=%s symbol=%s side=%s", user_id, order.symbol, order.side)
    except Exception as exc:
        logger.debug("Trade fill email skipped: %s", exc)


def _increment_fill_metrics(order: "OrderRequest", status: str = "filled") -> None:
    """Increment Prometheus fill counter. Best-effort."""
    try:
        from core.metrics import ORDERS_TOTAL

        ORDERS_TOTAL.labels(symbol=order.symbol, side=order.side, status=status).inc()
    except Exception as exc:
        logger.debug("Suppressed exception: %s", exc)


def _notify_paper_gate_and_online_learner(order: "OrderRequest", result: Any) -> None:
    """
    Notify the paper-trading gate fill counter and online learner.

    Both are Phase-3 components — failures must not affect the fill response.
    """
    try:
        from research.pipeline.paper_trading_gate import get_gate as _get_gate

        _get_gate().record_fill(pnl=float(getattr(result, "pnl", 0.0) or 0.0))
    except Exception as exc:
        logger.debug("gate.record_fill skipped: %s", exc)

    # Online learner: do NOT call notify_fill with a fabricated label=1 here.
    # The label (profitable=1 / loss=0) is only known when the trade closes.
    # Passing label=1 at fill time poisons the model by teaching it that every
    # REST-API order is profitable.  The trade-close path should call
    # notify_trade_close(features, realized_pnl) with the real outcome instead.
    logger.debug(
        "Online learner fill notification deferred to trade close: %s %s",
        order.side,
        order.symbol,
    )


async def _record_close_in_position_manager(
    symbol: str,
    *,
    closing_side: str | None,
    closed_side: str | None,
    filled_quantity: float,
    pre_order_quantity: float | None,
    fill_price: float,
    closed_position_id: str | None,
) -> tuple[str, str | None]:
    """Reflect a broker-PROVEN close or reduce in the position manager.

    Returns ``(position_state, error|None)``. Never opens a position: the fill
    closed one. A full close closes the manager's entry (or finds none to
    close) and is ``"closed"``. A partial reduce is ``"unresolved"``: the
    manager has no operation that lowers a quantity, so the broker now holds
    less than the manager says (or a remainder the manager never tracked), and
    the response says so rather than claiming a state it cannot record.

    The manager is ONE process-wide map keyed by symbol, with no user: an entry
    for this symbol may belong to another user's book or the engine's. It is
    closed only when its id is the closed position's id; any other entry is
    left untouched and reported, never closed on a guess.
    """
    full_close = pre_order_quantity is not None and filled_quantity >= pre_order_quantity - 1e-9
    try:
        from core.side import UnknownSideError, normalise_side
        from execution.position_manager import position_manager as _pm

        held = _pm.get_position(symbol)
        if not full_close:
            # D4: a proven reduce of the tracked entry lowers its quantity; any
            # other shape is left untouched and reported, never guessed.
            if held is not None and closed_position_id and str(held.position_id) == str(closed_position_id):
                try:
                    held_side = normalise_side(held.side)
                except UnknownSideError:
                    held_side = None
                tracked_matches = pre_order_quantity is not None and math.isclose(
                    float(held.quantity), float(pre_order_quantity), rel_tol=1e-9, abs_tol=1e-9
                )
                if held_side is not None and held_side == closed_side and not tracked_matches:
                    # Codex P2 (PR #434): the manager must have tracked exactly what
                    # the broker held before the order, or "tracked - fill" is not
                    # the broker's remainder (tracked 10, broker 8, reduce 3: 7 vs 5).
                    return (
                        "unresolved",
                        f"reduce of {filled_quantity} was posted, but the position manager tracked "
                        f"{held.quantity} where the broker held {pre_order_quantity} before the order; "
                        "nothing was changed — reconcile against the broker",
                    )
                if held_side is not None and held_side == closed_side:
                    try:
                        await _pm.reduce_position(symbol, filled_quantity, position_id=str(closed_position_id))
                        return "reduced", None
                    except (LookupError, ValueError) as exc:
                        return "unresolved", f"reduce of {filled_quantity} not recorded: {exc} — reconcile"
            held_text = (
                f"it holds {held.side} {held.quantity}" if held is not None else "it holds no position for this symbol"
            )
            return (
                "unresolved",
                f"reduce of {filled_quantity} by {closing_side} was posted, but the position manager's entry "
                f"could not be proven to be the reduced position ({held_text}; the broker holds the remainder "
                f"of {pre_order_quantity}) — reconcile against the broker",
            )
        if held is None:
            return "closed", None
        try:
            held_side = normalise_side(held.side)
        except UnknownSideError:
            held_side = None
        if not closed_position_id or str(held.position_id) != str(closed_position_id):
            return (
                "unresolved",
                f"the broker closed position {closed_position_id!r} but the position manager's "
                f"{symbol} entry is {held.position_id!r} ({held.side} {held.quantity}), which was left "
                "untouched — reconcile against the broker",
            )
        if held_side is None or held_side != closed_side:
            return (
                "unresolved",
                f"the broker closed a {closed_side} position but the position manager holds "
                f"{held.side} {held.quantity}, which was left untouched — reconcile against the broker",
            )
        import contextlib

        from execution.position_manager import PositionStateUnresolved

        try:
            await _pm.close_position(symbol, fill_price, metadata={"source": "rest_order_close"})
        except PositionStateUnresolved as exc:
            # The manager keeps the broker's close; only its persistence failed.
            unresolved: str | None = str(exc)
        else:
            unresolved = None
        with contextlib.suppress(Exception):
            _rm = getattr(_pm, "risk_manager", None)
            if _rm is not None:
                _rm.notify_position_closed(symbol)
        if unresolved is not None:
            logger.error("REST path: close of %s recorded in memory but not persisted: %s", symbol, unresolved)
            return "unresolved", unresolved
        return "closed", None
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        logger.error("REST path: broker-proven close of %s NOT reflected in the position manager (%s)", symbol, error)
        return "unresolved", error


_FEE_QUANTUM = Decimal("0.00000001")


def _money_decimal(value: Any) -> Decimal | None:
    """A finite non-negative monetary figure as an exact Decimal, else None.

    Through ``str`` (never ``Decimal(float)``, which inherits the binary error).
    """
    if value is None or isinstance(value, (bool, bytes)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return number if number.is_finite() and number >= 0 else None


def _split_reversal_fee(
    fill_fee: Any, measured_close_fee: Any, close_quantity: Decimal, fill_quantity: Decimal
) -> tuple[float | None, float | None]:
    """Split one reversing fill's fee into (close leg, open leg).

    The close leg carries the broker's MEASURED exit fee for the closed part
    when it reported one, otherwise the pro-rata share; it is quantised to
    ``_FEE_QUANTUM`` (ROUND_HALF_UP). The open leg is the exact Decimal
    remainder, so the two sum to the fill's fee exactly. Unknown stays None and
    is never turned into 0.0; a remainder below zero is unknown, not posted.
    """
    total = _money_decimal(fill_fee)
    close = _money_decimal(measured_close_fee)
    if close is None and total is not None and fill_quantity > 0:
        close = total * close_quantity / fill_quantity
    if close is not None:
        close = close.quantize(_FEE_QUANTUM, rounding=ROUND_HALF_UP)
    if total is None or close is None:
        return (float(close) if close is not None else None), None
    remainder = total - close
    if remainder < 0:
        return float(close), None
    return float(close), float(remainder)


async def _record_fill(
    order: "OrderRequest",
    result: Any,
    user_id: str,
    *,
    pre_order_position: Any | None = None,
) -> dict[str, Any]:
    """
    Post-fill notifications and response construction.

    All steps are best-effort — failures are logged but do not affect the
    HTTP response.  Steps:
      1. WebSocket broadcast
      2. FCM push notification
      3. Email notification
      4. Prometheus metric increment
      5. Paper-trading gate + online learner feedback

    *pre_order_position* is the broker's open position for this symbol, read
    BEFORE this order was routed (Lane 2 item 9). When this order's side is
    opposite that position's side, and its filled quantity does not exceed
    that position's quantity, the fill REDUCED or CLOSED that position rather
    than opening a new one, and must be posted to the ledger as a close --
    with the broker's measured gross P&L and exit fee -- never as a fresh
    `trade_open`.
    """

    # Requested quantity and an order acknowledgement cannot establish a fill.
    # Broker objects and dicts must carry explicit executed quantities/prices.
    def _get(*names: str) -> Any:
        for name in names:
            value = result.get(name) if isinstance(result, dict) else getattr(result, name, None)
            if value is not None:
                return value
        return None

    raw_id = _get("id", "order_id")
    order_id = str(raw_id) if raw_id is not None else "unknown"
    raw_status = _get("status")
    result_status = str(getattr(raw_status, "value", raw_status) or "").lower()
    if result_status in ("rejected", "error", "cancelled"):
        reason = _get("rejected_reason", "reason") or result_status
        logger.error("Order rejected by broker: user=%s order=%s status=%s", user_id, order_id, result_status)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order rejected: {reason}",
        )

    raw_quantity = _get("filled_quantity")
    if (
        raw_id
        and result_status in ("pending", "open", "accepted", "new", "submitted")
        and (raw_quantity is None or raw_quantity == 0)
    ):
        return {
            "status": result_status,
            "order_id": order_id,
            "filled_price": None,
            "filled_quantity": 0.0,
            "stop_loss_placed": None,
        }

    def _positive_number(value: Any) -> float | None:
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) and number > 0 else None

    filled_qty = _positive_number(raw_quantity)
    fill_price = _positive_number(_get("average_fill_price", "average_price", "fill_price"))
    if (
        result_status not in ("filled", "partial", "partially_filled", "partial_fill")
        or not raw_id
        or filled_qty is None
        or fill_price is None
        or filled_qty > order.quantity
    ):
        logger.error("Broker fill unverified: user=%s order=%s status=%s", user_id, order_id, result_status)
        return {
            "status": "uncertain",
            "order_id": order_id,
            "reason": "Broker fill unverified; reconcile this order before retrying",
            "filled_price": None,
            "filled_quantity": None,
            "stop_loss_placed": None,
        }

    from types import SimpleNamespace

    # Every fill consumer gets actual execution values, including dict results
    # and partial fills; none may send the requested size as the filled size.
    executed_order = order.model_copy(update={"quantity": filled_qty})
    executed_result = SimpleNamespace(
        id=order_id,
        average_fill_price=fill_price,
        filled_quantity=filled_qty,
        pnl=_get("pnl"),
        commission=_get("commission"),
    )
    logger.info(
        "Order filled: user=%s symbol=%s side=%s qty=%s order_id=%s",
        user_id,
        order.symbol,
        order.side,
        filled_qty,
        order_id,
    )

    # ── Classify this fill as an open or a close for the ledger (Lane 2 item 9) ──
    # A market order whose side is opposite an existing position does not open
    # a new one -- the broker reduces, or (filled quantity consuming the whole
    # position) closes, the position that was already there. Posting every
    # such fill as `trade_open` invented a fresh position in the books while
    # the broker's own measured gross P&L and exit fee for the reduce/close
    # went unposted.
    from core.side import UnknownSideError, normalise_side

    _pre_qty = (
        _positive_number(getattr(pre_order_position, "quantity", None)) if pre_order_position is not None else None
    )
    _pre_side: str | None = None
    if pre_order_position is not None:
        try:
            _pre_side = normalise_side(getattr(pre_order_position, "side", None))
        except UnknownSideError:
            _pre_side = None
    try:
        _order_side: str | None = normalise_side(order.side)
    except UnknownSideError:
        _order_side = None
    _is_close_fill = (
        pre_order_position is not None
        and _pre_side is not None
        and _order_side is not None
        and _pre_side != _order_side
        and _pre_qty is not None
        and filled_qty <= _pre_qty + 1e-9
    )

    # The broker's own closed-trade record is what PROVES the fill was a close.
    # Read before the position-manager step, which must not open a position
    # for a fill that closed one.
    _close_rec = None
    if _is_close_fill:
        _close_rec = await _closed_trade_record_for_symbol(
            user_id, order.symbol, expected_quantity=filled_qty, expected_price=fill_price
        )

    # A REVERSAL: opposite side and MORE than the pre-order position (long 2.0,
    # sell 3.0). A netting venue closes the 2.0 and opens 1.0 the other way.
    # This fell through to the opening branch and was posted as one trade_open
    # SELL 3.0 -- the close's P&L and exit fee never reached the books, and the
    # manager recorded SELL 3.0 while the broker held SELL 1.0. Proven by the
    # broker's closed-trade record for the PRE-ORDER quantity at this price; it
    # is then split into a close of that quantity and an open of the remainder.
    _reversal_rec = None
    _reversal_open_qty: float | None = None
    if (
        not _is_close_fill
        and pre_order_position is not None
        and _pre_side is not None
        and _order_side is not None
        and _pre_side != _order_side
        and _pre_qty is not None
        and filled_qty > _pre_qty + 1e-9
    ):
        _reversal_rec = await _closed_trade_record_for_symbol(
            user_id, order.symbol, expected_quantity=_pre_qty, expected_price=fill_price
        )
        if _reversal_rec is not None:
            _open_dec = Decimal(str(filled_qty)) - Decimal(str(_pre_qty))
            _reversal_open_qty = float(_open_dec) if _open_dec > 0 else None
            if _reversal_open_qty is None:
                _reversal_rec = None

    # ── An opposite fill the route cannot PROVE, on a non-paper venue ───────
    # On a venue without a closed-trade record (OANDA, MT5, ...) the fallback
    # below booked an opposite fill as `trade_open` on the closing side: a
    # netting venue holding BUY 2.0 that received SELL 2.0 closed the position,
    # and the books gained a SELL 2.0 the venue does not hold. That fill is a
    # close, a reduce or a reversal -- which one, and at what P&L, only the
    # venue can say -- so it is neither posted nor opened here: it is written
    # to the durable unconfirmed-fill trace for reconciliation, and the
    # response says it is unresolved. Same-side adds, fills with no pre-order
    # position, and the paper broker (which proves its closes) are unchanged.
    _pre_venue_is_paper = (
        pre_order_position is not None and getattr(pre_order_position, "venue_is_paper", False) is True
    )
    _pre_unknown = pre_order_position is not None and getattr(pre_order_position, "unknown", False) is True
    _unproven_fill = (
        pre_order_position is not None
        and not _pre_venue_is_paper
        and _close_rec is None
        and _reversal_rec is None
        and (_pre_unknown or _pre_side is None or _order_side is None or _pre_side != _order_side)
    )
    _unproven_reason: str | None = None
    if _unproven_fill:
        _unproven_reason = (
            "unproven opposite/unknown pre-order fill: the pre-order position "
            + (
                "could not be read"
                if _pre_unknown
                else f"was {_pre_side or 'an unreadable side'} {_pre_qty if _pre_qty is not None else '?'}"
            )
            + f" and this {order.side.upper()} {filled_qty} fill has no closed-trade proof from the venue. "
            "Do NOT recover it as trade_open; reconcile it as a close, reduce or reversal against the venue."
        )
        logger.error(
            "REST path: fill NOT classified for user=%s order=%s symbol=%s: %s",
            user_id,
            order_id,
            order.symbol,
            _unproven_reason,
        )

    # ── Record the fill in the position manager (P0 partial-fill) ───────────
    # The REST order path previously returned the fill result to the caller
    # without recording the position in PositionManager. A filled or
    # partially-filled order left a live, untracked position — invisible to
    # stop-loss/take-profit, risk exposure, and the dashboard. The
    # TradeExecutor path records positions; the REST path must do the same.
    is_partial = result_status in ("partial", "partially_filled", "partial_fill")
    position_recorded = False
    position_state: str | None = None
    position_error: str | None = None
    _reversal_close_state: str | None = None
    _reversal_close_error: str | None = None
    if _reversal_rec is not None:
        # First leg: the broker-proven FULL close of the pre-order position.
        _reversal_close_state, _reversal_close_error = await _record_close_in_position_manager(
            order.symbol,
            closing_side=_order_side,
            closed_side=_pre_side,
            filled_quantity=float(_pre_qty),
            pre_order_quantity=_pre_qty,
            fill_price=fill_price,
            closed_position_id=str(getattr(pre_order_position, "id", "") or "") or None,
        )
    if _close_rec is not None:
        # A broker-proven close or reduce (Lane 2 item 9). This step used to
        # call `open_position` for it regardless: with the position already
        # tracked (the manager is keyed by symbol) that raised
        # PositionAlreadyOpenError and the response said "unresolved" for a
        # close the ledger had just posted; with it untracked, it SUCCEEDED and
        # recorded a phantom position on the closing side.
        position_state, position_error = await _record_close_in_position_manager(
            order.symbol,
            closing_side=_order_side,
            closed_side=_pre_side,
            filled_quantity=filled_qty,
            pre_order_quantity=_pre_qty,
            fill_price=fill_price,
            closed_position_id=str(getattr(pre_order_position, "id", "") or "") or None,
        )
    elif _unproven_fill:
        # Not opened on the closing side: the manager would then track a
        # position the venue does not hold.
        position_state = "unresolved"
        position_error = _unproven_reason
    else:
        try:
            from execution.position_manager import position_manager as _pm

            await _pm.open_position(
                symbol=order.symbol,
                side=order.side.upper() if order.side.upper() in ("BUY", "SELL") else "BUY",
                # A reversal opens only what is left after the close it began with.
                quantity=_reversal_open_qty if _reversal_rec is not None else filled_qty,
                entry_price=fill_price,
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
                position_id=order_id,
            )
            # Notify risk manager so the open-position count is accurate (S1-04).
            # PositionManager may not hold a risk_manager reference directly;
            # the TradeExecutor does. Best-effort: skip if not wired.
            import contextlib

            with contextlib.suppress(Exception):
                _rm = getattr(_pm, "risk_manager", None)
                if _rm is not None:
                    _rm.notify_position_opened(order.symbol)
            if is_partial:
                _remainder = order.quantity - filled_qty
                logger.warning(
                    "REST partial fill: user=%s symbol=%s requested=%s filled=%s "
                    "remainder=%s order_id=%s — remainder NOT resubmitted; "
                    "reconcile against the broker for the unfilled portion",
                    user_id,
                    order.symbol,
                    order.quantity,
                    filled_qty,
                    _remainder,
                    order_id,
                )
            position_recorded = True
        except Exception as exc:
            # NOT silent. The broker filled; the platform did not record the position.
            # That leaves a live position with no stop armed, no risk exposure and no
            # dashboard row — invisible until something goes wrong at the venue. The
            # fix is not to fail the response (the fill is real and the caller must
            # know about it) but to say the position state is UNRESOLVED, so the
            # operator looks and reconciliation has something to chase.
            position_recorded = False
            position_error = f"{type(exc).__name__}: {exc}"
            logger.error(
                "REST path: position NOT recorded for user=%s order=%s (%s) — the broker holds an "
                "open position this platform does not: no stop, no exposure count, no dashboard row",
                user_id,
                order_id,
                position_error,
            )
        position_state = "recorded" if position_recorded else "unresolved"
        if _reversal_rec is not None and _reversal_close_state != "closed":
            # The open leg cannot make up for a close leg the manager did not
            # reflect: report the first failure, never overwrite it.
            position_state = "unresolved"
            position_error = "; ".join(
                part
                for part in (
                    f"close leg: {_reversal_close_error or _reversal_close_state}",
                    f"open leg: {position_error}" if position_error else None,
                )
                if part
            )

    # ── Post the fill to the authoritative ledger ───────────────────────────
    # This route placed orders, recorded positions, broadcast fills, sent
    # push and email, incremented metrics and returned `status: success` —
    # and never wrote a single ledger entry. Not "wrote and swallowed the
    # error": never wrote. Every order placed through REST therefore produced
    # a position the dashboard could see and a book that did not contain it.
    #
    # The posting itself is shared with TradeExecutor so the two routes cannot
    # describe different books.
    # The ATOMIC writer, not the bare posting spec: it records the local trade
    # row and the ledger postings together, so a fill cannot end up in one and
    # not the other.
    from finance.fill_posting import record_fill_in_one_transaction

    if _close_rec is not None:
        # Proven by the broker's own matching closed-trade record (Lane 2
        # item 9) -- post the close it actually measured, never a guess.
        # Without that evidence (a broker with no `get_closed_trades`, a
        # record that does not match this fill, a stop-loss race between the
        # pre-order read and this fill), on the PAPER broker this falls
        # through to the ordinary `trade_open` posting below, unchanged; on any
        # other venue an unproven opposite fill is traced as unresolved
        # (`_unproven_fill`), never posted as an open on the closing side. A
        # fill this route cannot PROVE was a close must not be posted as one
        # on a guess, and must not go unposted either.
        _pre_position_id = str(getattr(pre_order_position, "id", "") or "") or None
        accounting_state, accounting_error = await _post_rest_close_to_ledger(
            user_id,
            position_id=_pre_position_id or order_id,
            closed_quantity=_close_rec.get("closed_quantity", filled_qty),
            realized_pnl=_close_rec.get("gross_pnl"),
            exit_price=_close_rec.get("exit_price", fill_price),
            entry_price=getattr(pre_order_position, "entry_price", None),
            symbol=order.symbol,
            side=_pre_side,
            fill_ref=_close_rec.get("fill_ref"),
            exit_fee=_close_rec.get("exit_fee"),
            # The WHOLE position's outstanding entry fee before this close
            # (read from the pre-order snapshot), never the closed
            # portion's share that the trade record itself carries.
            position_entry_fee=getattr(pre_order_position, "entry_commission", None),
        )
    elif _reversal_rec is not None:
        # Two postings, in this order, each its own transaction: the CLOSE of the
        # pre-order position (the same writer the close path uses, under the
        # closed position's id -- never this order's id, which the open leg
        # takes as its UNIQUE client_order_id), then the OPEN of the remainder.
        # The fill's one fee is split in Decimal so the legs sum to it exactly.
        _close_fee, _open_fee = _split_reversal_fee(
            _get("commission"),
            _reversal_rec.get("exit_fee"),
            Decimal(str(_pre_qty)),
            Decimal(str(filled_qty)),
        )
        _pre_position_id = str(getattr(pre_order_position, "id", "") or "")
        if _pre_position_id:
            _close_state, _close_error = await _post_rest_close_to_ledger(
                user_id,
                position_id=_pre_position_id,
                closed_quantity=_reversal_rec.get("closed_quantity", _pre_qty),
                realized_pnl=_reversal_rec.get("gross_pnl"),
                exit_price=_reversal_rec.get("exit_price", fill_price),
                entry_price=getattr(pre_order_position, "entry_price", None),
                symbol=order.symbol,
                side=_pre_side,
                fill_ref=_reversal_rec.get("fill_ref"),
                exit_fee=_close_fee,
                position_entry_fee=getattr(pre_order_position, "entry_commission", None),
            )
        else:
            _close_state, _close_error = (
                "unconfirmed",
                "the reversed position has no id at the broker, so its close cannot be posted "
                "against its open -- reconcile this position",
            )
        _open_state, _open_error = record_fill_in_one_transaction(
            order_ref=order_id,
            account_id=str(user_id),
            symbol=order.symbol,
            side=order.side.upper(),
            quantity=_reversal_open_qty,
            price=fill_price,
            commission=_open_fee,
            entry_type="trade_open",
        )
        if _close_state == "posted" and _open_state == "posted":
            accounting_state, accounting_error = "posted", None
        else:
            accounting_state = "unconfirmed"
            accounting_error = "; ".join(
                f"{leg} leg: {err or state}"
                for leg, state, err in (("close", _close_state, _close_error), ("open", _open_state, _open_error))
                if state != "posted"
            )
    elif _unproven_fill:
        from finance.fill_posting import trace_unconfirmed_fill

        accounting_state, accounting_error = trace_unconfirmed_fill(
            _unproven_reason or "unproven opposite/unknown pre-order fill",
            order_ref=order_id,
            account_id=str(user_id),
            symbol=order.symbol,
            side=order.side.upper(),
            quantity=filled_qty,
            price=fill_price,
        )
    else:
        accounting_state, accounting_error = record_fill_in_one_transaction(
            order_ref=order_id,
            # Ledger account identity: the user's id. The route has no account object
            # here, and inventing one (a broker account number read from elsewhere)
            # would let two different callers post to one book.
            account_id=str(user_id),
            symbol=order.symbol,
            side=order.side.upper(),
            quantity=filled_qty,
            price=fill_price,
            commission=_get("commission"),
            entry_type="trade_open",
        )
    if accounting_state != "posted":
        logger.error(
            "REST path: fill NOT recorded in the authoritative ledger for user=%s order=%s: %s",
            user_id,
            order_id,
            accounting_error,
        )

    await _broadcast_fill_ws(executed_order, executed_result, user_id)
    _send_fill_push(executed_order, executed_result, user_id)
    _send_fill_email(executed_order, executed_result, user_id)
    # Fix: metrics must distinguish partial fills from full fills.
    _increment_fill_metrics(executed_order, status="partial" if is_partial else "filled")
    _notify_paper_gate_and_online_learner(executed_order, executed_result)

    brackets_requested = bool(_get("brackets_requested"))
    sl_placed = bool(_get("brackets_applied")) if brackets_requested else None
    return {
        # `status` still describes the BROKER's outcome, because that is what it
        # has always meant and callers size their next order from it. The
        # accounting outcome is reported separately rather than folded in: a fill
        # that the books did not record is still a fill, and pretending otherwise
        # would be its own lie. What must never happen again is a response that
        # gives the caller no way to tell the two apart.
        "status": ("success" if result_status == "filled" and filled_qty == order.quantity else "partial"),
        "order_id": order_id,
        "filled_price": fill_price,
        "filled_quantity": filled_qty,
        "stop_loss_placed": sl_placed,
        "accounting_state": ("posted" if accounting_state == "posted" else "unconfirmed"),
        "accounting_error": None if accounting_state == "posted" else accounting_error,
        # Separate from the accounting state on purpose: these are two different
        # failures. The books can be right while the position manager is wrong
        # (a ledger post with no tracked position), and vice versa. Collapsing
        # them would hide one behind the other.
        # "recorded" (an opening fill the manager now tracks), "closed" (a
        # broker-proven full close, reflected in the manager) or "unresolved"
        # (the manager does not match the broker; `position_error` says why).
        "position_state": position_state,
        "position_error": position_error,
    }


def _check_subscription_gate(user_id: str, role: str = "user") -> None:
    """
    Enforce Starter-plan requirement for live trading.

    Skipped for admin and superadmin roles — platform operators are not
    required to hold a paid subscription on their own platform.

    Skipped in test/CI environments, paper-trading mode, and when the
    monetization module is unavailable.  Raises HTTP 403 when the user's
    active plan is below 'starter'.
    """
    # Platform operators are exempt from the subscription gate.
    if role in ("admin", "superadmin"):
        return

    app_env = os.getenv("APP_ENV", "test").lower()
    broker_type = os.getenv("BROKER_TYPE", "paper").lower()

    if app_state is None or app_env in ("test", "ci", "testing", "") or broker_type in ("paper", ""):
        return

    try:
        from monetization.subscription import plan_gate, subscription_manager

        sub = subscription_manager.get_user_subscription(user_id)
        user_plan = sub.tier.value if (sub and sub.is_active() and hasattr(sub.tier, "value")) else "free"
        if not plan_gate("starter", user_plan):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "PLAN_LIMIT_EXCEEDED",
                    "required_plan": "starter",
                    "current_plan": user_plan,
                    "message": "Live trading requires a Starter subscription or above.",
                },
            )
    except ImportError:
        # Monetization module unavailable — fail OPEN on the subscription gate
        # (do not block trading because billing is down), but make it LOUD so an
        # accidental bypass of the paywall in production is never silent.
        logger.warning(
            "Subscription gate bypassed for user=%s — monetization module unavailable. "
            "Live trading proceeded WITHOUT a plan check.",
            user_id,
        )


@router.post(
    "/orders",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    summary="Place a market order",
)
@router.post(
    "/order",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    summary="Place a market order (legacy singular alias)",
    include_in_schema=False,
)
async def place_order(
    order: OrderRequest,
    response: Response,
    user: TokenPayload = Depends(require_kyc),
    _role: TokenPayload = Depends(require_role("trader")),
    _rl: None = Depends(_order_rate_limit_dep),
    idempotency_key: str | None = Header(
        None,
        alias="Idempotency-Key",
        max_length=200,
        description=(
            "Optional. Send a unique value per intended order and this endpoint "
            "will place it at most once, returning the original response if the "
            "request is retried. Strongly recommended for any client that retries "
            "on timeout."
        ),
    ),
) -> dict[str, Any]:
    """
    Place a new order.

    Requires: Bearer token with role >= 'trader'.
    Rate-limited to ORDER_RATE_LIMIT orders per ORDER_RATE_WINDOW seconds per user.
    Passes through RiskManager.assess_risk() and CVaR gate before broker execution.
    Symbol and quantity are validated against server-side allowlists.

    Decomposed into focused sub-functions for testability and safety:
      _validate_order()   — broker availability + prop-firm rules
      _apply_risk_checks() — RiskManager + CVaR gate
      _log_compliance()   — pre-execution audit record
      _route_to_broker()  — broker submission
      _record_fill()      — WebSocket/FCM/email/Prometheus + response
    """
    # ── The pre-trade gates, recorded as they decide (F-77) ──────────────────
    # Every gate below appends what it decided to `gates`, and the run is written
    # to the decision ledger before anything reaches a broker. A refusal is kept
    # — that is the case somebody asks about afterwards — and a permit is kept
    # because it is the permission an auditor needs to see. The run is written
    # before the broker is called, so an order that exists always has a readable
    # decision behind it, and a ledger that cannot be written stops the order:
    # a trade nobody can evidence is not one this platform places.
    return await place_order_for_user(
        order,
        user,
        idempotency_key=idempotency_key,
        source="api.trading.place_order",
        response=response,
    )


async def place_mobile_order(
    order: dict[str, Any], claims: dict[str, Any], idempotency_key: str | None
) -> dict[str, Any]:
    """The mobile v2 order route's handler (D1): the REST /orders path, nothing else.

    Same checks as ``POST /orders``' dependencies -- role >= trader, KYC, the
    order rate limit -- then ``place_order_for_user`` (kill switch, every
    pre-trade gate, the per-user account, Idempotency-Key, ledger).
    """
    from api.auth import _ROLE_RANK, require_kyc

    user = TokenPayload(**claims)
    if _ROLE_RANK.get(user.role, -1) < _ROLE_RANK.get("trader", 999):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role 'trader' required")
    require_kyc(None, user)  # type: ignore[arg-type]
    _check_order_rate_limit(user.sub)
    request = OrderRequest(**{k: v for k, v in order.items() if v is not None})
    return await place_order_for_user(
        request, user, idempotency_key=idempotency_key, source="mobile.api_v2.place_order"
    )


async def close_mobile_trade(trade_id: str, claims: dict[str, Any]) -> dict[str, Any]:
    """The mobile v2 trade-close route's handler: the REST ``DELETE /positions/{id}``.

    Role >= trader, then ``close_position`` itself: ownership on a shared venue
    (403 when it cannot be verified), the caller's own account, and the broker's
    answer read by ``interpret_broker_ack`` -- 404 absent, 409 refused, 502
    unknown. The mobile route used to close any id on the shared broker and say
    "closed" whatever came back.
    """
    from api.auth import _ROLE_RANK

    user = TokenPayload(**claims)
    if _ROLE_RANK.get(user.role, -1) < _ROLE_RANK.get("trader", 999):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role 'trader' required")
    return await close_position(trade_id, user)


async def _broker_margin(user_id: str) -> tuple[float | None, float | None]:
    """(margin_used, margin_available) as the user's broker reports them, else unknown (WP-H).

    Replaces a flat 2%-of-notional figure computed here for every instrument
    and every broker. The paper broker now reports the margin its positions use
    (core.contract_spec); a live broker reports its venue's. Anything missing
    or non-finite is (None, None): unknown is shown as unknown, never as 0.
    """
    try:
        info = await _user_broker_call(user_id, "get_account_info")
    except Exception as exc:
        logger.debug("Broker margin unavailable: %s", exc)
        return None, None
    if info is None:
        return None, None
    used = getattr(info, "margin_used", None)
    avail = getattr(info, "margin_available", None)
    if isinstance(info, dict):
        used, avail = info.get("margin_used"), info.get("margin_available")
    try:
        used_f, avail_f = float(used), float(avail)
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(used_f) and math.isfinite(avail_f)):
        return None, None
    return used_f, avail_f


def _register_mobile_order_handler() -> None:
    """D1: the mobile v2 order route places orders through place_mobile_order only.

    ``mobile`` may not import ``api``, so the handler is published in
    ``core.order_handlers``; the mobile route reads it per request and refuses
    while it is None.
    """
    # Through core.order_handlers, never by importing mobile.api_v2: that import
    # built the mobile app before the JWT secret was loaded (a placeholder with
    # no auth routes), because api/__init__.py imports this module.
    import core.order_handlers as _order_handlers

    _order_handlers.mobile_order_handler = place_mobile_order
    _order_handlers.mobile_close_handler = close_mobile_trade


async def place_order_for_user(
    order: "OrderRequest",
    user: TokenPayload,
    *,
    idempotency_key: str | None,
    source: str,
    response: Any = None,
) -> dict[str, Any]:
    """The pre-trade gates and the order lifecycle, for every route that opens exposure.

    ``POST /orders``, ``POST /positions/{id}/hedge`` and GraphQL ``placeOrder``
    call this. Each used to list the gates by hand, and the copies drifted:
    GraphQL ran no synthetic-data-source or authority-ladder gate and skipped
    the idempotency claim, the safety kernel, the decision ledger and the
    durable intent journal. The caller authenticates and authorises (role, KYC,
    rate limit); everything from here on is shared.

    The gates, recorded as they decide (F-77): every gate appends what it
    decided to ``gates``, and the run is written to the decision ledger before
    anything reaches a broker. A refusal is kept, a permit is kept, and a ledger
    that cannot be written stops the order.
    """
    gates: list[dict[str, Any]] = []
    # Liveness comes from the broker this account resolves to, not from env vars that can
    # drift from it; the three live-only gates below all receive it.
    force_live = await _account_is_live(user.sub)
    try:
        _run_gate(gates, "subscription_gate", lambda: _check_subscription_gate(user.sub, user.role))
        _run_gate(gates, "kill_switch", _check_kill_switch)  # hard block — must be first
        _run_gate(gates, "trading_paused", _check_trading_paused)  # soft halt set by superadmin /engine/pause
        _run_gate(
            gates,
            "synthetic_data_source",
            lambda: _check_synthetic_data_source(symbol=order.symbol, force_live=force_live),
        )  # P0: block synthetic→live
        _run_gate(
            gates, "live_deployment_gates", lambda: _check_live_deployment_gates(force_live=force_live)
        )  # Sharpe gate + CI model guard
        await _run_gate_async(
            gates,
            "standing_limits",
            lambda: _check_manual_standing_limits(user, order, force_live=force_live),
        )
        _run_gate(
            gates, "authority_ladder", lambda: _check_authority_ladder(user, order, force_live=force_live)
        )  # RESTRICTED + approval token
    except HTTPException as refuse:
        raise _with_decision_header(refuse, _record_refusal(user.sub, order, gates, idempotency_key)) from None

    # Idempotency is claimed inside the lifecycle, before any side effect, so a
    # retry cannot slip past the checks and reach the broker a second time.
    # (The engine→broker hop is guarded by the write-ahead intent journal in
    # execution/trade_executor.py::_journal_intent (S7-02), not by the unused
    # UNIQUE(client_order_id) column.)
    return await _run_order_lifecycle(
        order,
        user,
        idempotency_key=idempotency_key,
        source=source,
        response=response,
        gates=gates,
    )


async def _check_position_state_resolved(order: "OrderRequest") -> str:
    """Refuse new risk in a symbol whose persisted position state is stale.

    ``PositionManager`` marks a symbol unresolved when a broker-proven close or
    reduce could not be written to Redis. Its own refusal is in ``open_position``,
    which runs after the broker fill, so it refused tracking, not risk. This runs
    before the broker. A reduce of the tracked position is still admitted, since
    it lowers exposure.
    """
    from execution.order_gate import canonical_symbol
    from execution.position_manager import position_manager as _pm

    key = canonical_symbol(order.symbol)
    unresolved = {s: why for s, why in _pm.unresolved_persistence().items() if canonical_symbol(s) == key}
    if not unresolved:
        return "no unresolved position state"
    side = order.side.upper()
    for symbol in unresolved:
        pos = _pm.get_position(symbol)
        if pos is not None and pos.side != side and order.quantity <= float(pos.quantity) * (1 + 1e-9):
            return f"reduces the tracked {symbol} position"
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "error": "position_state_unresolved",
            "symbol": order.symbol,
            "reason": "; ".join(unresolved.values()),
            "remedy": [
                "The broker changed this position but the change was not persisted. "
                "It is retried on every reconcile tick; new risk in this symbol is refused until it succeeds.",
            ],
        },
    )


async def _run_order_lifecycle(
    order: "OrderRequest",
    user: TokenPayload,
    *,
    idempotency_key: str | None,
    source: str,
    response: Any = None,
    gates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Everything that must happen between the pre-trade gates and a returned fill.

    This body used to live inline in `place_order`, and that was the defect the
    external review found in the hedge route: `POST /positions/{id}/hedge` called
    `_route_to_broker()` directly, so a hedge skipped idempotency claiming, the
    safety kernel, order validation, the risk manager, the CVaR gate, the compliance
    log, the durable order-intent journal and the decision ledger. A hedge is a new
    exposure and must clear the same gates as any other order; "hedging" is not a
    reason to be trusted.

    The caller is responsible for running the PRE-trade gates first (`gates`), since
    those decide whether this function is reached at all.

    *source* labels the intent journal so an operator can tell a hedge from an
    ordinary order when reconciling.
    """
    gates = [] if gates is None else gates
    body = order.model_dump()
    if idempotency_key:
        # P0-D: Live execution must not proceed with a per-worker idempotency
        # fallback. Without a durable store, two workers could each admit one
        # copy of the same order — a duplicate position. Fail closed.
        if not _idem.redis_available():
            from brokers.paper_trading import PaperTradingBroker as _PTB

            try:
                from core.account_registry import get_account_registry as _get_reg

                resolution = await _get_reg().resolve(user.sub)
                is_paper = isinstance(resolution.broker, _PTB)
            except Exception:
                is_paper = True
            if not is_paper:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "Durable idempotency store is unavailable. Live order "
                        "execution is refused — a retried order could be placed "
                        "twice without a shared durable store. Retry once Redis "
                        "is restored."
                    ),
                )
        try:
            replayed = _idem.begin(user.sub, idempotency_key, body)
        except _idem.IdempotencyKeyReused as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from None
        except _idem.IdempotencyConflict as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
        if replayed is not None:
            # The order already exists. Return the original response rather than
            # placing a second one.
            if response is not None:
                response.headers["Idempotency-Replayed"] = "true"
            logger.info("order replay served from idempotency store for user %s", user.sub)
            return replayed

    try:
        await _run_gate_async(gates, "safety_kernel", lambda: _admit_order_safety(order, user.sub, idempotency_key))
        await _run_gate_async(gates, "order_validation", lambda: _validate_order(order, user.sub))
        await _run_gate_async(gates, "position_state_resolved", lambda: _check_position_state_resolved(order))
        await _apply_risk_checks(order, user.sub, gates=gates)
    except HTTPException as refuse:
        # Release rather than cache the failure: a rejected order must remain
        # retryable with the same key, otherwise the client is locked out of
        # ever placing it.
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise _with_decision_header(refuse, _record_refusal(user.sub, order, gates, idempotency_key)) from None
    except RiskDecisionStorageUnavailable:
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise
    except Exception:
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise

    # The gates permitted. Record that before the broker is asked, so the
    # permission cannot exist without its evidence.
    try:
        decision_id = _record_decision(user.sub, order, gates, outcome="permitted", request_ref=idempotency_key)
    except RiskDecisionStorageUnavailable as exc:
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Risk decision ledger unavailable — the order was not placed because the decision "
                f"that permitted it could not be recorded ({type(exc).__name__})"
            ),
        ) from exc

    # Releasing the key is correct ONLY for a failure that proves the order was
    # not submitted (HFX-EXEC-005). Once the broker has been asked, a timeout, a
    # reset or a failure while recording its answer leaves the order possibly
    # live; freeing the key then let the client's retry place a second one. Those
    # cases keep the key reserved as "outcome unknown" and refuse a retry.
    try:
        _log_compliance(order, user.sub)
    except Exception:
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise

    # ── Durable order-intent journal (P0-C) ──────────────────────────────────
    # The REST order route submits through the broker adapter directly, which
    # bypasses TradeExecutor._journal_intent. For live execution this means a
    # crash between broker ack and position tracking leaves an untracked live
    # order with no durable intent record. Mirror the executor's write-ahead
    # pattern here so every execution route has the same guarantee.
    # One id, journalled here and sent to the broker as its client order id, so
    # an ambiguous outcome can be looked up at the venue by the id it was sent
    # with. It used to be the raw Idempotency-Key, which the broker never saw.
    client_order_id = _venue_client_order_id(user.sub, idempotency_key)
    journal_intent = {
        "id": client_order_id,
        "client_order_id": client_order_id,
        "idempotency_key": idempotency_key,
        "symbol": order.symbol,
        "side": order.side,
        "quantity": float(order.quantity),
        "status": "intent",
        "stop_loss": order.stop_loss,
        "take_profit": order.take_profit,
        "source": source,
    }
    try:
        _journal_write_order_intent(user.sub, journal_intent)
    except HTTPException:
        # Refused before the broker was asked: nothing was submitted.
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise

    # Read the pre-order position BEFORE the broker is asked (Lane 2 item 9):
    # once the broker fills an order whose side is opposite an existing
    # position, that position is already reduced or merged away, and there
    # is nothing left to read to tell a close from an open. On the paper
    # broker an unreadable pre-order position means this fill is posted as an
    # open, same as before; on any other venue it is UNKNOWN, and an opposite
    # or unclassifiable fill is recorded as unresolved, not as an open.
    pre_order_position = await _find_open_position_by_symbol(user.sub, order.symbol)

    reconcile_by = f" Reconcile it at the broker by client order id {client_order_id}."
    try:
        result = await _route_to_broker(order, user.sub, client_order_id=client_order_id)
    except OrderOutcomeUnknown as exc:
        if idempotency_key:
            _idem.mark_unknown(user.sub, idempotency_key, body)
        raise OrderOutcomeUnknown(detail=f"{exc.detail}{reconcile_by}") from exc
    except HTTPException:
        # A refusal raised before the venue was asked: nothing was submitted.
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise
    except Exception as exc:
        if idempotency_key:
            _idem.mark_unknown(user.sub, idempotency_key, body)
        raise OrderOutcomeUnknown(
            detail=(
                "The broker was asked and the order's outcome is unknown: do not resubmit it, with "
                "this Idempotency-Key or a new one, until its status has been checked." + reconcile_by
            ),
        ) from exc

    try:
        placed = await _record_fill(order, result, user.sub, pre_order_position=pre_order_position)
    except HTTPException:
        # `_record_fill` raises 400 for a DEFINITIVE broker rejection
        # (status rejected/error/cancelled): the broker answered "no", so the
        # order is not live and the key may be reused.
        if idempotency_key:
            _idem.release(user.sub, idempotency_key)
        raise
    except Exception as exc:
        # The broker already answered, so the order may exist even though
        # recording it failed.
        if idempotency_key:
            _idem.mark_unknown(user.sub, idempotency_key, body)
        raise OrderOutcomeUnknown(
            detail=(
                "The broker answered but the order could not be recorded, so it may exist: do not "
                "resubmit it, with this Idempotency-Key or a new one, until its status has been checked." + reconcile_by
            ),
        ) from exc

    # `_record_fill` answers "uncertain" when the broker's reply does not prove a
    # fill: an adapter's "uncertain"/"unknown" status (a timeout or reset after
    # the POST), or a "filled" with no id, price or a quantity above the order.
    # The order may exist. It used to be stored as a COMPLETED request and
    # returned as a success-shaped body, so the key looked settled; it is now
    # reserved as UNKNOWN until an operator has checked the venue, and the
    # caller gets a 502 naming the id to check.
    if str(placed.get("status") or "") == "uncertain":
        if idempotency_key:
            _idem.mark_unknown(user.sub, idempotency_key, body)
        logger.error(
            "Order outcome UNKNOWN: user=%s client_order_id=%s symbol=%s side=%s qty=%s — %s",
            user.sub,
            client_order_id,
            order.symbol,
            order.side,
            order.quantity,
            placed.get("reason"),
        )
        raise OrderOutcomeUnknown(
            detail=(
                "The broker was asked but its answer does not prove a fill, so the order's outcome is "
                "unknown: do not resubmit it, with this Idempotency-Key or a new one, until its status "
                "has been checked." + reconcile_by
            ),
        )

    # Bind the order to the decision that permitted it. Insert-once: a second
    # permit for the same order id does not replace the first. A link failure
    # does not un-place a placed order — it is logged, and the read path then
    # says the decision was not recorded rather than inventing one.
    placed_order_id = str(placed.get("order_id") or "")
    if placed_order_id:
        try:
            if not risk_decision_ledger().link_order(decision_id, placed_order_id):
                logger.warning(
                    "order %s already had a decision link; decision %s was not linked",
                    placed_order_id,
                    decision_id,
                )
        except RiskDecisionStorageUnavailable:
            logger.exception(
                "decision %s could not be linked to order %s — the order is placed and the link is missing",
                decision_id,
                placed_order_id,
            )

    if response is not None:
        response.headers["X-Risk-Decision"] = decision_id
    if idempotency_key:
        _idem.complete(user.sub, idempotency_key, body, jsonable_encoder(placed))
    return placed


async def _collect_orders(user: TokenPayload, status_filter: str | None = None) -> list[dict]:
    """
    Build the caller's order rows from the broker, falling back to the ledger.

    One function, because there are now two readers: the list below and the
    single-record route. When they were separate implementations the record
    route could disagree with the list about what an order *is* — the same
    class of drift that let a position's open time reach the browser empty
    while the broker held it. The collection is ownership-scoped by
    construction: an isolated account reads its own broker, and on a live
    single-account venue the broker is not used at all and the ledger rows are
    filtered by ``user.sub``. An order that is not this caller's therefore
    never appears here, which is what makes the 404 in ``get_order`` meaningful
    rather than decorative.
    """
    orders: list[dict] = []

    # 1. Live orders from this user's own account.
    #
    # This read used app_state.broker directly and applied no ownership filter
    # of any kind, so every authenticated user saw every other user's live
    # orders — symbol, side, size and price. It was the least protected of the
    # trading reads: /positions at least filtered, this did not.
    #
    # On a live single-account venue the orders belong to the deployment rather
    # than to the caller, and the broker cannot attribute them, so they are not
    # shown at all; the DB fallback below returns the caller's own filled orders.
    resolution = await _resolve_account(user.sub)
    broker = resolution.broker if resolution.isolated else None
    if broker is not None:
        try:
            raw_orders: list[Any] = []
            if hasattr(broker, "get_orders"):
                raw_orders = await _call_on(broker, "get_orders") or []
            elif hasattr(broker, "get_open_orders"):
                raw_orders = await _call_on(broker, "get_open_orders") or []

            for o in raw_orders:
                o_dict = o.__dict__ if hasattr(o, "__dict__") else (o if isinstance(o, dict) else {})
                raw_status = o_dict.get("status", "open")
                order_status = str(getattr(raw_status, "value", raw_status)).lower()
                if status_filter and order_status != status_filter.lower():
                    continue
                raw_price = next(
                    (
                        o_dict.get(key)
                        for key in ("average_price", "price", "limit_price")
                        if o_dict.get(key) is not None
                    ),
                    None,
                )
                raw_filled = next(
                    (o_dict.get(key) for key in ("filled_quantity", "filled") if o_dict.get(key) is not None),
                    None,
                )
                orders.append(
                    {
                        "order_id": str(o_dict.get("order_id") or o_dict.get("id", "")),
                        "symbol": str(o_dict.get("symbol", "")),
                        "side": str(getattr(o_dict.get("side"), "value", o_dict.get("side", ""))),
                        "order_type": str(getattr(o_dict.get("type"), "value", o_dict.get("order_type") or "market")),
                        "quantity": float(o_dict.get("quantity") or o_dict.get("units", 0)),
                        # `filled_quantity` and `stop_price` are both on the broker's
                        # Order (brokers/base.py:185-196) and were dropped here, so an
                        # order that filled 0.05 of 1.00 looked identical to one that
                        # filled completely — and an order carrying a stop looked like
                        # one without. The list's job is the row; the record's job is
                        # this, and a partial fill is the first thing a trader needs
                        # from an order they clicked on.
                        "filled_quantity": float(raw_filled) if raw_filled is not None else None,
                        "price": float(raw_price) if raw_price is not None else None,
                        "stop_price": (float(o_dict["stop_price"]) if o_dict.get("stop_price") is not None else None),
                        "status": order_status,
                        "created_at": str(
                            o_dict.get("timestamp") or o_dict.get("created_at") or o_dict.get("time", "")
                        ),
                        "filled_at": str(o_dict.get("filled_at") or o_dict.get("fill_time") or ""),
                    }
                )
        except Exception as exc:
            logger.debug("GET /orders broker fetch failed: %s", exc)

    # 2. Filled orders from trade DB when broker unavailable or no open orders.
    # `_query_trades` applies its offset while merging the session and durable
    # sources. Fetch from zero here and paginate exactly once below; slicing the
    # already-paged result made offset 200 return an empty page and reported a
    # total for only that batch.
    if not orders:
        trades = await _query_trades(user.sub, None, 5000, 0)
        for t in trades:
            t_dict = _trade_to_dict(t)
            order_status = "filled"
            if status_filter and order_status != status_filter.lower():
                continue
            orders.append(
                {
                    "order_id": t_dict["trade_id"],
                    "symbol": t_dict["symbol"],
                    "side": t_dict["side"],
                    "order_type": "market",
                    "quantity": t_dict["quantity"],
                    "price": t_dict["entry_price"],
                    # A ledger row IS a completed fill, so its filled quantity is its
                    # quantity. No stop is recorded on the row, and `None` says so
                    # rather than `0.0`, which would read as a stop at price zero.
                    "filled_quantity": float(t_dict["quantity"] or 0),
                    "stop_price": None,
                    "status": order_status,
                    "created_at": t_dict["entry_time"],
                    "filled_at": t_dict["entry_time"],
                }
            )

    return orders


# ---------------------------------------------------------------------------
# Live-order approval queue: the trader's side (owner decision 2026-12-13).
# A trader asks for one exact live order; a DIFFERENT superadmin approves it at
# /api/superadmin/trading/live-order-approvals with a fresh TOTP code; the order is
# then placed with ``approval_request_id`` and spends the approval once. The policy
# is ai/authority/live_order_queue.py. Nothing here places an order or lifts a gate.
# ---------------------------------------------------------------------------


class LiveApprovalRequestBody(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    side: str = Field(..., pattern=r"^(?i:buy|sell)$")
    quantity: float = Field(..., gt=0)
    reason: str = Field(..., min_length=1, max_length=500)


def _live_queue_http(exc: Any) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"gate": exc.gate, "detail": exc.message})


def _live_queue_public(view: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in view.items() if k != "recorded_state"}


@router.post(
    "/live-approvals",
    status_code=status.HTTP_201_CREATED,
    summary="Ask a second person to approve one exact live order",
)
async def request_live_order_approval(
    body: LiveApprovalRequestBody,
    user: TokenPayload = Depends(require_kyc),
    _role: TokenPayload = Depends(require_role("trader")),
) -> dict[str, Any]:
    from fastapi.concurrency import run_in_threadpool

    from ai.authority import live_order_queue as q

    try:
        view = await run_in_threadpool(
            lambda: q.request_approval(
                requester=str(user.sub),
                symbol=body.symbol,
                side=body.side,
                quantity=Decimal(str(body.quantity)),
                reason=body.reason,
            )
        )
    except q.QueueRefusal as exc:
        raise _live_queue_http(exc) from exc
    return _live_queue_public(view)


@router.get("/live-approvals/mine", summary="My live-order approval requests")
async def my_live_order_approvals(
    user: TokenPayload = Depends(require_kyc),
    _role: TokenPayload = Depends(require_role("trader")),
) -> dict[str, Any]:
    from fastapi.concurrency import run_in_threadpool

    from ai.authority import live_order_queue as q

    try:
        rows = await run_in_threadpool(lambda: q.list_requests(requested_by=str(user.sub)))
    except q.QueueRefusal as exc:
        raise _live_queue_http(exc) from exc
    return {"mode": q.queue_mode(), "requests": [_live_queue_public(r) for r in rows]}


@router.post("/live-approvals/{request_id}/cancel", summary="Withdraw my live-order approval request")
async def cancel_live_order_approval(
    request_id: str,
    user: TokenPayload = Depends(require_kyc),
    _role: TokenPayload = Depends(require_role("trader")),
) -> dict[str, Any]:
    from fastapi.concurrency import run_in_threadpool

    from ai.authority import live_order_queue as q

    try:
        view = await run_in_threadpool(lambda: q.cancel(request_id, actor=str(user.sub)))
    except q.QueueRefusal as exc:
        raise _live_queue_http(exc) from exc
    return _live_queue_public(view)


@router.get("/orders", summary="List open and recent orders")
async def get_orders(
    user: TokenPayload = Depends(get_current_user),
    status_filter: Annotated[
        str | None,
        Query(alias="status", description="Filter by order status (open, filled, cancelled)"),
    ] = None,
    symbol: Annotated[str | None, Query(max_length=20, description="Filter to one symbol")] = None,
    side: Annotated[str | None, Query(max_length=8, description="Filter by side: buy | sell")] = None,
    order_type: Annotated[str | None, Query(alias="type", max_length=20, description="Filter by order type")] = None,
    quantity_filter: Annotated[
        float | None, Query(alias="quantity", ge=0, allow_inf_nan=False, description="Exact quantity filter")
    ] = None,
    price_filter: Annotated[
        float | None, Query(alias="price", allow_inf_nan=False, description="Exact limit/price filter")
    ] = None,
    filled_filter: Annotated[
        float | None, Query(alias="filled", ge=0, allow_inf_nan=False, description="Exact filled quantity filter")
    ] = None,
    created_filter: Annotated[
        str | None, Query(alias="created", max_length=64, description="Created timestamp substring filter")
    ] = None,
    quantity_min: Annotated[float | None, Query(alias="quantityMin", ge=0, allow_inf_nan=False)] = None,
    quantity_max: Annotated[float | None, Query(alias="quantityMax", ge=0, allow_inf_nan=False)] = None,
    price_min: Annotated[float | None, Query(alias="priceMin", allow_inf_nan=False)] = None,
    price_max: Annotated[float | None, Query(alias="priceMax", allow_inf_nan=False)] = None,
    filled_min: Annotated[float | None, Query(alias="filledMin", ge=0, allow_inf_nan=False)] = None,
    filled_max: Annotated[float | None, Query(alias="filledMax", ge=0, allow_inf_nan=False)] = None,
    created_from: Annotated[str | None, Query(alias="createdFrom", max_length=10)] = None,
    created_to: Annotated[str | None, Query(alias="createdTo", max_length=10)] = None,
    sort: Annotated[
        str | None, Query(max_length=32, description="Sort the complete filtered result before pagination")
    ] = None,
    sort_dir: Annotated[str, Query(alias="sortDir", pattern="^(asc|desc)$")] = "asc",
    view: Annotated[
        str | None,
        Query(
            max_length=64,
            description="Apply a saved view by id; explicit query filters win over the view's",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Any:
    """
    Return open and recent orders for the authenticated user.

    Reads from the broker's order list when available; falls back to the
    trade history DB for filled orders when the broker is not connected.

    Query params:
      status  — filter by order status: open | filled | cancelled (optional)
      limit   — max rows (1–500, default 50)
      offset  — pagination offset
    """
    # WP-10: one scope drives the page, the count and the total.
    #
    # The collection is gathered unfiltered and every filter is applied here, in
    # one place, so `count <= total <= total_unfiltered` is a property of the
    # response rather than a coincidence of three separate queries. The applied
    # filters are echoed back: a saved view is only meaningful if the caller can
    # see that the server filtered by what the view said, and a UI that renders a
    # number beside a table can prove the two share a scope instead of trusting
    # that they do.
    saved_view: dict | None = None
    applied: dict[str, object] = {}
    if status_filter:
        applied["status"] = status_filter.lower()
    if symbol:
        applied["symbol"] = symbol.upper()
    if side:
        normalised_side = side.lower()
        if normalised_side not in {"buy", "sell"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"side must be 'buy' or 'sell', got {side!r}",
            )
        applied["side"] = normalised_side
    if order_type:
        applied["type"] = order_type.lower()
    if quantity_filter is not None:
        applied["quantity"] = quantity_filter
    if price_filter is not None:
        applied["price"] = price_filter
    if filled_filter is not None:
        applied["filled"] = filled_filter
    if created_filter:
        applied["created"] = created_filter

    numeric_ranges = {
        "quantity_min": quantity_min,
        "quantity_max": quantity_max,
        "price_min": price_min,
        "price_max": price_max,
        "filled_min": filled_min,
        "filled_max": filled_max,
    }
    applied.update({key: value for key, value in numeric_ranges.items() if value is not None})
    for key, value in (("created_from", created_from), ("created_to", created_to)):
        if value:
            try:
                applied[key] = date.fromisoformat(value).isoformat()
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=f"{key} must be an ISO date (YYYY-MM-DD)"
                ) from exc
    if created_from and created_to and created_from > created_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="createdFrom must be on or before createdTo"
        )
    for lower, upper in ((quantity_min, quantity_max), (price_min, price_max), (filled_min, filled_max)):
        if lower is not None and upper is not None and lower > upper:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="range minimum must not exceed its maximum"
            )

    if view:
        from api.saved_views import saved_view_store
        from persistence.saved_view_store import (
            SavedViewInvalid,
            SavedViewStorageUnavailable,
        )

        try:
            saved_view = saved_view_store().get(user.sub, view)
        except SavedViewStorageUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"saved_view_store_unavailable: {exc}; this is not a claim the view is missing",
            ) from exc
        if saved_view is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"no saved view {view!r} belongs to this account",
            )
        if saved_view["resource"] != "orders":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"that saved view describes {saved_view['resource']!r}, not orders; "
                    "applying it here would answer a different question than it asks"
                ),
            )
        try:
            from persistence.saved_view_store import validate_filters

            merged = {**validate_filters("orders", saved_view["filters"]), **applied}
        except SavedViewInvalid as exc:  # pragma: no cover - stored views are validated on write
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        applied = merged

    all_orders = await _collect_orders(user, None)
    total_unfiltered = len(all_orders)

    def _matches(order: dict) -> bool:
        for key, wanted in applied.items():
            if key == "symbol":
                if str(order.get("symbol", "")).upper() != wanted:
                    return False
            elif key in {"quantity", "price", "filled"}:
                field = {"quantity": "quantity", "price": "price", "filled": "filled_quantity"}[key]
                actual = order.get(field)
                try:
                    if actual is None or not math.isclose(float(actual), float(wanted), rel_tol=1e-9, abs_tol=1e-9):
                        return False
                except (TypeError, ValueError):
                    return False
            elif key.endswith(("_min", "_max")) and key.rsplit("_", 1)[0] in {"quantity", "price", "filled"}:
                base, bound = key.rsplit("_", 1)
                field = {"quantity": "quantity", "price": "price", "filled": "filled_quantity"}[base]
                try:
                    actual = float(order.get(field))
                    threshold = float(wanted)
                    if bound == "min" and actual < threshold or bound == "max" and actual > threshold:
                        return False
                except (TypeError, ValueError):
                    return False
            elif key in {"created_from", "created_to"}:
                raw_created = order.get("created_at", order.get("timestamp"))
                try:
                    created_at = datetime.fromisoformat(str(raw_created).replace("Z", "+00:00")).date()
                    boundary = date.fromisoformat(str(wanted))
                    if key == "created_from" and created_at < boundary or key == "created_to" and created_at > boundary:
                        return False
                except (TypeError, ValueError):
                    return False
            elif key == "created":
                if str(wanted).casefold() not in str(order.get("created_at", "")).casefold():
                    return False
            elif key == "type":
                if str(order.get("order_type", order.get("type", ""))).lower() != str(wanted).lower():
                    return False
            elif str(order.get(key, "")).lower() != str(wanted).lower():
                return False
        return True

    orders = [order for order in all_orders if _matches(order)]
    if sort:
        sort_fields = {
            "created_at": "created_at",
            "symbol": "symbol",
            "side": "side",
            "type": "order_type",
            "quantity": "quantity",
            "limit_price": "price",
            "filled_quantity": "filled_quantity",
            "status": "status",
        }
        field = sort_fields.get(sort)
        if field is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported order sort field: {sort}")

        def _sort_value(order: dict) -> tuple[bool, object, str]:
            value = order.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                key: object = float(value)
            else:
                key = str(value or "").casefold()
            # The order ID breaks ties deterministically so pages do not move
            # between requests that share a primary sort value.
            return value is None, key, str(order.get("order_id") or "")

        orders.sort(key=_sort_value, reverse=sort_dir == "desc")
    page = orders[offset : offset + limit]
    return {
        "orders": page,
        "count": len(page),
        "total": len(orders),
        "total_unfiltered": total_unfiltered,
        "offset": offset,
        "limit": limit,
        "applied_filters": applied,
        "scope": {
            "resource": "orders",
            "user": user.sub,
            "view_id": saved_view["view_id"] if saved_view else None,
            "view_name": saved_view["name"] if saved_view else None,
            "counted_from": "the same filtered collection this page was sliced from",
        },
    }


@router.get("/orders/{order_id}", summary="Get one order record")
async def get_order(
    order_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Return a single order of the caller's, by id.

    This is the read the blotter's drill-down needs and the only verb the
    ``/orders/{order_id}`` path was missing — ``DELETE`` (cancel) and ``PATCH``
    (modify) were both here, so an order could be changed and cancelled through
    a URL that could not be read.

    Scope: resolved through the same collection the list endpoint serves, so an
    order belonging to another account is simply absent from it and answers 404
    — the same answer as an id that does not exist. That is deliberate: a 403
    would confirm the id is real.

    An absent field stays absent. Nothing is defaulted to zero here; a caller
    that needs a figure the record does not carry must render it as unknown.
    """
    orders = await _collect_orders(user, None)
    wanted = str(order_id)
    for row in orders:
        if str(row.get("order_id") or "") == wanted:
            return row
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Order '{order_id}' not found.",
    )


@router.get("/orders/{order_id}/risk-decision", summary="Why this order was permitted or refused")
async def get_order_risk_decision(
    order_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """The pre-trade decision behind one order of the caller's (F-77).

    Three answers, and the difference between them is the point:

    * **200 with the decision** — every gate that ran, what each decided, why,
      the hash of the request inputs it was made against, and when.
    * **200 with ``recorded: false``** and a reason — the order exists but no
      decision is linked to it (placed before this ledger existed, or placed by
      a path that does not run the pre-trade gates). This is *not* a claim that
      nothing was checked, and the response says so.
    * **503** — the ledger could not be read. Never a 404: the absence of the
      store is not the absence of a decision.

    An order belonging to another account is 404, resolved through the same
    collection the list endpoint serves — the same answer as an id that does not
    exist, because a 403 would confirm the id is real.
    """
    orders = await _collect_orders(user, None)
    if not any(str(row.get("order_id") or "") == str(order_id) for row in orders):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order '{order_id}' not found.")

    try:
        decision = risk_decision_ledger().decision_for_order(str(order_id))
    except RiskDecisionStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "risk_decision_ledger_unavailable",
                "message": (
                    "the pre-trade decision ledger could not be read — this is not a claim that no "
                    "decision was recorded"
                ),
                "reason": type(exc).__name__,
                "order_id": order_id,
            },
        ) from exc

    if decision is None:
        return {
            "order_id": order_id,
            "recorded": False,
            "reason": (
                "no pre-trade decision is linked to this order — it was placed before the decision ledger "
                "existed, or by a path that does not run the pre-trade gates"
            ),
            "not_a_claim": "this is not a claim that no risk check ran",
            "decision": None,
        }
    return {
        "order_id": order_id,
        "recorded": True,
        "reason": None,
        "not_a_claim": None,
        "decision": decision,
    }


@router.get("/risk-decisions/{decision_id}", summary="One pre-trade decision, by id")
async def get_risk_decision(
    decision_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """A refusal's record, looked up by the id its own 403 carried.

    A refused order has no order id — nothing reached the broker — so the
    decision's id is the only handle on it. It travels on the ``X-Risk-Decision``
    header of the refusal, and this is the read that header implies.

    Another account's decision is 404, the same answer as an unknown id: the id
    is useless to the caller either way and 403 would confirm it exists.
    """
    try:
        decision = risk_decision_ledger().decision(str(decision_id))
    except RiskDecisionStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "risk_decision_ledger_unavailable",
                "message": (
                    "the pre-trade decision ledger could not be read — this is not a claim that no "
                    "decision was recorded"
                ),
                "reason": type(exc).__name__,
                "decision_id": decision_id,
            },
        ) from exc

    if decision is None or str(decision.get("user_ref")) != str(user.sub):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk decision '{decision_id}' not found.",
        )
    return decision


@router.get("/history", summary="Trade history (alias for /trades)")
async def get_history(
    user: TokenPayload = Depends(get_current_user),
    symbol: str | None = Query(None, max_length=20),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """
    Return paginated trade history for the authenticated user.

    Alias for ``GET /api/trading/trades`` — provided for frontend compatibility.

    Query params:
      symbol  — filter by symbol (optional)
      limit   — max rows (1–1000, default 100)
      offset  — pagination offset
    """
    trades = await _query_trades(user.sub, symbol, limit, offset)
    return {
        "trades": [_trade_to_dict(t) for t in trades],
        "count": len(trades),
        "offset": offset,
        "limit": limit,
    }


@router.get("/balance", summary="Account balance (alias for /account)")
async def get_balance(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the authenticated user's account balance and equity.

    Alias for ``GET /api/trading/account`` — provided for frontend compatibility.
    Returns a simplified subset: balance, equity, margin_used, margin_available,
    daily_pnl, currency.
    """
    broker = getattr(app_state, "broker", None) if app_state else None
    if broker is None and not (await _resolve_account(user.sub)).isolated:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not available",
        )
    raw = await _user_broker_call(user.sub, "get_account_info")

    def _f(obj: Any, *keys: str, default: float = 0.0) -> float:
        for k in keys:
            v = getattr(obj, k, None) if not isinstance(obj, dict) else obj.get(k)
            if v is not None:
                try:
                    return float(v)
                except (TypeError, ValueError):  # nosec B110 — try next key on cast failure
                    pass
        return default

    def _s(obj: Any, *keys: str, default: str = "") -> str:
        for k in keys:
            v = getattr(obj, k, None) if not isinstance(obj, dict) else obj.get(k)
            if v is not None:
                return str(v)
        return default

    balance = _f(raw, "balance", "nav", "net_liquidation")
    equity = _f(raw, "equity", "balance", "nav") or balance
    margin_used = _f(raw, "margin_used", "margin", "used_margin")
    margin_avail = _f(raw, "margin_available", "free_margin", "available_margin") or (equity - margin_used)
    daily_pnl = _f(raw, "daily_pnl", "day_pnl", "realized_pnl")

    return {
        "balance": round(balance, 2),
        "equity": round(equity, 2),
        "margin_used": round(margin_used, 2),
        "margin_available": round(margin_avail, 2),
        "daily_pnl": round(daily_pnl, 2),
        "currency": _s(raw, "currency", "base_currency", default="USD"),
    }


def _owned_position_ids(user: TokenPayload) -> set[str]:
    """IDs of the open positions belonging to *user*.

    Used **only** when the caller's account is not isolated — i.e. on a live
    single-account venue, where one real account is shared by the deployment and
    the broker cannot tell two users apart. On a paper deployment each user has
    their own broker (``core.account_registry``), so its ``get_positions()``
    already returns their rows and only theirs; filtering on top of that would
    hide a user's own positions, because paper position ids are symbols and do
    not match the database row ids.

    Fail closed: a broker position with no owning DB row is hidden rather than
    shown to everyone.

    Operators are not exempt. This used to return ``None`` — meaning *apply no
    filter* — for admin and superadmin, which is why a superadmin saw, and was
    seen in, the whole book. Whole-book access now lives on the operator
    endpoints, which name the account explicitly and are audited.
    """
    if app_state is None or getattr(app_state, "db_session_factory", None) is None:
        # No database to establish ownership. Showing the shared book to an
        # ordinary user would leak other traders' activity, so show nothing.
        logger.warning(
            "Position ownership cannot be established (no DB session factory) — "
            "returning an empty book for user=%s rather than leaking the shared engine.",
            user.sub,
        )
        return set()
    try:
        from database.models import Position as _Pos

        with app_state.db_session_factory() as _db:
            rows = _db.query(_Pos.id).filter(_Pos.user_id == user.sub).all()
        return {str(r[0]) for r in rows}
    except Exception as exc:
        logger.warning(
            "Position ownership lookup failed for user=%s (%s) — returning an empty book.",
            user.sub,
            exc,
        )
        return set()


@router.get("/positions", response_model=list[PositionResponse])
async def get_positions(
    user: TokenPayload = Depends(get_current_user),
) -> list[PositionResponse]:
    """Get the authenticated user's open positions — theirs and only theirs.

    Every role, including admin and superadmin, sees its own account here. The
    whole book is available on the operator endpoints, which say so and are
    audited.

    Returns an empty list when the broker is not yet initialised so the
    frontend positions table renders cleanly during cold-start.
    """
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        return []

    resolution = await _resolve_account(user.sub)
    positions = await _call_on(resolution.broker, "get_positions")

    if not resolution.isolated:
        # Live single-account venue: one real account behind every user, so the
        # broker cannot separate them and database ownership is the only
        # attribution available. Fails closed — an unattributable position is
        # hidden rather than shown to everyone.
        owned = _owned_position_ids(user)
        total = len(positions)
        positions = [p for p in positions if str(getattr(p, "id", "")) in owned]
        if total != len(positions):
            logger.debug(
                "Positions filtered by ownership: user=%s visible=%d hidden=%d (%s)",
                user.sub,
                len(positions),
                total - len(positions),
                resolution.reason,
            )

    result = []
    for p in positions:
        entry = float(getattr(p, "entry_price", 0) or 0)
        current = float(getattr(p, "current_price", entry) or entry)
        pnl = float(getattr(p, "unrealized_pnl", 0) or 0)
        pnl_pct = ((current - entry) / entry * 100) if entry > 0 else 0.0
        # The broker's Position carries its open time in `timestamp` (base.py:238,
        # set on fill at paper_trading.py:2061). This projection looked only for
        # `opened_at`/`created_at`, so a live paper position arrived at the
        # browser with `opened_at: ""` and both surfaces that read it rendered an
        # invalid date. Absent is absent — but this value EXISTS and was dropped.
        opened_at = getattr(p, "opened_at", None) or getattr(p, "created_at", None) or getattr(p, "timestamp", None)
        if hasattr(opened_at, "isoformat"):
            opened_at_str = opened_at.isoformat()  # type: ignore[union-attr]
        else:
            opened_at_str = str(opened_at) if opened_at else ""
        sl = getattr(p, "stop_loss", None) or getattr(p, "sl_price", None) or getattr(p, "stop_price", None)
        tp = getattr(p, "take_profit", None) or getattr(p, "tp_price", None) or getattr(p, "take_profit_price", None)
        realized = float(getattr(p, "realized_pnl", 0) or 0)
        result.append(
            PositionResponse(
                id=p.id,
                symbol=p.symbol,
                side=p.side.value if hasattr(p.side, "value") else str(p.side),
                quantity=p.quantity,
                size=p.quantity,
                entry_price=entry,
                current_price=current,
                unrealized_pnl=pnl,
                realized_pnl=realized,
                unrealized_pnl_pct=round(pnl_pct, 4),
                opened_at=opened_at_str,
                stop_loss=float(sl) if sl is not None else None,
                take_profit=float(tp) if tp is not None else None,
            )
        )
    return result


async def _find_open_position(user_id: str, position_id: str) -> Any | None:
    """The broker's own record for *position_id*, or None.

    Read through the same ownership-scoped path as `GET /positions`, so the close
    accounting cannot see a position the user is not allowed to close. Returns
    None rather than raising: the close has already been confirmed by the venue at
    the point this is called, and failing here must not turn a completed close
    into an error response. The caller reports unconfirmed accounting instead.
    """
    try:
        resolution = await _resolve_account(user_id)
        broker = getattr(resolution, "broker", None) if resolution is not None else None
        if broker is None and app_state is not None:
            broker = getattr(app_state, "broker", None)
        if broker is None:
            return None
        import copy

        from execution.broker_call import call_broker

        # `get_positions` is `async def` on every adapter here, the paper broker
        # included. This used to call it without awaiting, iterate the coroutine,
        # raise "'coroutine' object is not iterable" into the except below and
        # return None for EVERY position, so each caller posted its close as
        # unconfirmed ("entry price is unavailable").
        positions = await call_broker(broker.get_positions)
        for position in positions or []:
            if str(getattr(position, "id", "")) == str(position_id):
                # A copy, not the broker's own object: the paper broker mutates
                # its Position in place on a partial close, and this is read as
                # the PRE-close record. All attributes are kept, unlike the
                # fixed-field snapshot in `_find_open_position_by_symbol`,
                # because callers read fields beyond those.
                return copy.copy(position)
        return None
    except Exception as exc:
        logger.warning("Could not read position %s for close accounting: %s", position_id, exc)
        return None


async def _find_open_position_by_symbol(user_id: str, symbol: str) -> Any | None:
    """The broker's own open-position record for *symbol* (any side), or None.

    Read BEFORE an order is routed to the broker (Lane 2 item 9). A market
    order whose side is opposite an existing position does not open a fresh
    position -- the broker reduces or closes the existing one -- but the
    order route had no record of what stood there before the fill, so it
    could not tell a close from an open and posted every fill as
    `trade_open`. Capturing the pre-order position here, by symbol rather
    than by id (the route has no position id yet when the order is placed),
    is what lets the caller tell the two apart afterwards.

    Read on EVERY venue. It used to return None at once for a broker without
    `get_closed_trades`, so on such a venue (OANDA, MT5, ...) an opposite
    fill that closed a position was booked as a new open on the closing
    side. The snapshot carries ``venue_is_paper``; `_record_fill` uses it to
    refuse to classify an unproven opposite fill on a non-paper venue.

    Returns None when there is no position (or, on the paper broker, when it
    cannot be read -- unchanged). On a non-paper or unresolvable venue a read
    that fails returns `_PRE_ORDER_POSITION_UNKNOWN`: the position that stood
    there is unknown, which is not the same as "there was none".
    """
    from brokers.paper_trading import PaperTradingBroker

    venue_is_paper = False
    try:
        resolution = await _resolve_account(user_id)
        broker = getattr(resolution, "broker", None) if resolution is not None else None
        if broker is None and app_state is not None:
            broker = getattr(app_state, "broker", None)
        if broker is None:
            return None
        venue_is_paper = isinstance(broker, PaperTradingBroker)
        if venue_is_paper and not callable(getattr(broker, "get_closed_trades", None)):
            return None
        from types import SimpleNamespace

        from execution.broker_call import call_broker

        positions = await call_broker(broker.get_positions)
        if not venue_is_paper:
            return _venue_pre_order_snapshot(positions, symbol)
        for position in positions or []:
            if str(getattr(position, "symbol", "")).upper() == str(symbol).upper():
                # Snapshot the fields this caller needs as plain values. The
                # broker's own position objects are mutated in place by the
                # very order this read is meant to compare against -- e.g. a
                # reduce updates `position.quantity` on the SAME object
                # already returned here -- so holding a live reference would
                # silently compare the post-fill state to itself.
                return SimpleNamespace(
                    id=getattr(position, "id", None),
                    symbol=getattr(position, "symbol", None),
                    side=getattr(position, "side", None),
                    quantity=getattr(position, "quantity", None),
                    entry_price=getattr(position, "entry_price", None),
                    entry_commission=getattr(position, "entry_commission", None),
                    venue_is_paper=venue_is_paper,
                    unknown=False,
                )
        return None
    except Exception as exc:
        if venue_is_paper:
            logger.warning("Could not read pre-order position for %s: %s", symbol, exc)
            return None
        logger.error(
            "Could not read the pre-order position for %s on a non-paper venue: %s -- this order's "
            "fill cannot be classified as an open or a close and will be recorded as unresolved",
            symbol,
            exc,
        )
        return _PRE_ORDER_POSITION_UNKNOWN


def _venue_symbol_key(value: Any) -> str:
    """`XAU_USD`, `XAU/USD`, `xauusd` -> `XAUUSD`: venues spell instruments differently."""
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def _venue_pre_order_snapshot(positions: Any, symbol: str) -> Any | None:
    """The pre-order snapshot from a NON-PAPER venue's `get_positions()` answer.

    Adapters disagree on shape: `brokers.base.Position` objects (OANDA's
    `XAU_USD` spelling), or dicts carrying `instrument`/`symbol` and a SIGNED
    size (`net_units`, `long_units`+`short_units`, IBKR's `position`). An exact
    attribute match on `.symbol` saw none of them, which reads as "no position"
    and books an opposite fill as an open. An entry whose instrument cannot be
    read, or an answer that is not a list, makes the position UNKNOWN; a
    matching entry whose side or size cannot be read is returned with side
    None, which `_record_fill` treats as unclassifiable.
    """
    from core.side import UnknownSideError, normalise_side

    if positions is None:
        return None
    if not isinstance(positions, (list, tuple)):
        return _PRE_ORDER_POSITION_UNKNOWN

    def _field(obj: Any, *names: str) -> Any:
        for name in names:
            value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
            if value is not None:
                return value
        return None

    def _number(value: Any) -> float | None:
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    wanted = _venue_symbol_key(symbol)
    for position in positions:
        instrument = _field(position, "symbol", "instrument")
        if not instrument:
            return _PRE_ORDER_POSITION_UNKNOWN
        if _venue_symbol_key(instrument) != wanted:
            continue
        side: Any = None
        quantity: float | None = None
        raw_side = _field(position, "side", "direction")
        if raw_side is not None:
            try:
                side = normalise_side(raw_side)
            except UnknownSideError:
                side = None
            raw_qty = _number(_field(position, "quantity", "units", "size"))
            quantity = abs(raw_qty) if raw_qty is not None else None
        else:
            signed = _number(_field(position, "net_units", "position", "units"))
            if signed is None:
                long_units = _number(_field(position, "long_units"))
                short_units = _number(_field(position, "short_units"))
                if long_units is not None or short_units is not None:
                    signed = (long_units or 0.0) + (short_units or 0.0)
            if signed is not None:
                if signed == 0:
                    continue  # a net-flat record is not a position
                side = "BUY" if signed > 0 else "SELL"
                quantity = abs(signed)
        return _SimpleNamespace(
            id=_field(position, "id", "position_id", "trade_id"),
            symbol=instrument,
            side=side,
            quantity=quantity,
            entry_price=_field(position, "entry_price", "average_price", "avg_cost"),
            entry_commission=_field(position, "entry_commission"),
            venue_is_paper=False,
            unknown=False,
        )
    return None


#: The pre-order position on a non-paper venue could not be read. Distinct from
#: None ("no position"): a fill against it is not booked as an open.
_PRE_ORDER_POSITION_UNKNOWN: Any = _SimpleNamespace(
    id=None,
    symbol=None,
    side=None,
    quantity=None,
    entry_price=None,
    entry_commission=None,
    venue_is_paper=False,
    unknown=True,
)


async def _post_rest_close_to_ledger(
    user_id: str,
    *,
    position_id: str,
    closed_quantity: Any,
    realized_pnl: Any,
    exit_price: Any,
    entry_price: Any,
    symbol: Any,
    side: Any,
    fill_ref: str | None = None,
    exit_fee: Any = None,
    position_entry_fee: Any = None,
    pnl_basis: str = "gross",
) -> tuple[str, str | None]:
    """Record a CONFIRMED close through REST in the book and in the trade row.

    FEES (owner decision 2026-11-23): *realized_pnl* is GROSS and *exit_fee* is
    posted as its own line; *position_entry_fee* is the position's outstanding
    entry fee, posted once only if its open never posted one. A fee of None is
    unknown and posts nothing. Where the venue reports only a P&L net of fees,
    the caller passes ``pnl_basis="net"`` and the ledger lines say so.

    Why this exists
    ---------------
    The REST open path posts; the REST close, partial-close and close-all routes
    did not. A position closed through REST therefore left its margin reserved in
    the ledger for ever, and its realised P&L never reached the books — while the
    executor's identical operation released both. The same trade, depending only
    on which button the trader pressed, produced two different books.

    Everything here is measured, not assumed. The quantity, the exit price and
    the realised P&L come from the broker's own close acknowledgement or from the
    position record; nothing is derived from the request. When a figure is
    absent the close is NOT posted, because a close posted with a guessed exit
    price is worse than an unposted one: it looks settled, so nobody looks again.

    Returns (accounting_state, error|None). Callers must surface the state; a
    broker-confirmed close with accounting_state != "posted" means the venue is
    flat and the books are not.
    """

    def _positive(value: Any) -> float | None:
        if value is None or isinstance(value, (bool, str, bytes)):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    def _finite(value: Any) -> float | None:
        if value is None or isinstance(value, (bool, str, bytes)):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    def _fee(value: Any) -> float | None:
        # A fee is measured or unknown. Unknown stays None so nothing is posted
        # for it; it is never turned into 0.0.
        number = _finite(value)
        return number if number is not None and number >= 0 else None

    qty = _positive(closed_quantity)
    exit_px = _positive(exit_price)
    pnl = _finite(realized_pnl)
    entry_px = _positive(entry_price)

    if qty is None or exit_px is None:
        return (
            "unconfirmed",
            "close confirmed by the broker but its measured quantity/exit price is missing, "
            "so it cannot be posted — reconcile this position against the broker",
        )
    if pnl is None:
        # A confirmed close with no measured P&L is UNKNOWN, not zero. Posting a
        # zero would make a losing trade look flat in the books.
        return (
            "unconfirmed",
            "close confirmed by the broker but its realized P&L was not reported, so the "
            "books would record a different result than the venue — reconcile this position",
        )
    if entry_px is None:
        return (
            "unconfirmed",
            "entry price is unavailable, so the margin reserved at open cannot be released "
            "at the right notional — reconcile this position",
        )

    # The CLOSED position's side, through the one side vocabulary. This read
    # `str(side).upper() in ("BUY", "LONG")`, and a broker `Position.side` is
    # `OrderSide.BUY`, whose str() is "ORDERSIDE.BUY" -- so every long closed
    # from a broker Position record was posted as a BUY, the same side as its
    # open. An unrecognisable side is not guessed.
    from core.side import UnknownSideError, normalise_side

    try:
        position_side = normalise_side(side)
    except UnknownSideError:
        return (
            "unconfirmed",
            f"the closed position's side ({side!r}) is not recognisable, so the closing "
            "side cannot be posted — reconcile this position",
        )

    from finance.fill_posting import record_fill_in_one_transaction

    return record_fill_in_one_transaction(
        order_ref=str(position_id),
        account_id=str(user_id),
        symbol=str(symbol or ""),
        side="SELL" if position_side == "BUY" else "BUY",
        quantity=qty,
        price=exit_px,
        realized_pnl=pnl,
        entry_type="trade_close",
        entry_price=entry_px,
        fill_ref=fill_ref,
        commission=_fee(exit_fee),
        entry_commission=_fee(position_entry_fee),
        pnl_basis=pnl_basis,
    )


async def _closed_trade_record_for_symbol(
    user_id: str, symbol: str, *, expected_quantity: float | None = None, expected_price: float | None = None
) -> dict | None:
    """The most recent CLOSED trade for *symbol* at the broker, or None.

    `_last_close_record` only reflects a close recorded through the broker's
    own `close_position()` / `partial_close_position()` methods (Lane 2 item
    9). A plain opposite-side `place_order()` call -- how the normal REST
    order route reduces or closes an existing position -- merges into the
    position and appends a closed-trade record without going through either
    of those, so `_last_close_record` never sees it. This reads the broker's
    closed-trade history directly instead, which both paths append to.

    *expected_quantity* / *expected_price* tie the match to THIS fill rather
    than merely the newest closed trade for the symbol, so a stale record
    (e.g. a close raced by another caller) falls through to the caller's
    `trade_open` fallback instead of posting the wrong trade's P&L.
    """
    try:
        resolution = await _resolve_account(user_id)
        broker = getattr(resolution, "broker", None) if resolution is not None else None
        if broker is None and app_state is not None:
            broker = getattr(app_state, "broker", None)
        if broker is None:
            return None
        getter = getattr(broker, "get_closed_trades", None)
        if not callable(getter):
            return None
        from execution.broker_call import call_broker

        trades = await call_broker(getter)
    except Exception as exc:
        logger.warning("closed-trade record for %s could not be read: %s", symbol, exc)
        return None
    for trade in trades or []:
        if str(getattr(trade, "symbol", "")).upper() != str(symbol).upper():
            continue
        gross = getattr(trade, "gross_pnl", None)
        if gross is None:
            continue
        if expected_quantity is not None:
            trade_qty = getattr(trade, "exit_quantity", None)
            if trade_qty is None or abs(float(trade_qty) - expected_quantity) > 1e-6:
                continue
        if expected_price is not None:
            trade_price = getattr(trade, "exit_price", None)
            if trade_price is None or abs(float(trade_price) - expected_price) > 1e-6:
                continue
        return {
            "gross_pnl": gross,
            "exit_fee": getattr(trade, "exit_commission", None),
            # NOT the position's whole outstanding entry fee -- this is only
            # the CLOSED PORTION's share of it. The caller must pass the
            # position's full pre-close entry fee separately (it is read from
            # the pre-order position snapshot, before this trade record ever
            # existed); see `_close_summary` in brokers/paper_trading.py for
            # the same distinction made on the broker's own close paths.
            "closed_portion_entry_fee": getattr(trade, "entry_commission", None),
            "closed_quantity": getattr(trade, "exit_quantity", None),
            "exit_price": getattr(trade, "exit_price", None),
            "fill_ref": getattr(trade, "trade_id", None),
        }
    return None


async def _last_close_record(user_id: str, position_ref: Any) -> dict | None:
    """The broker's measured record of the close it just confirmed, or None.

    A full close answers with a bare acknowledgement, so the figures the books
    need — gross P&L, the exit fee, the outstanding entry fee, the exit price and
    the fill id — are read from the broker that measured them. A broker without
    the accessor gives None, and the caller falls back to what it has.
    """
    if not position_ref:
        return None
    try:
        broker = (await _resolve_account(user_id)).broker
    except Exception:  # absence of the record is handled by the caller
        return None
    getter = getattr(broker, "get_last_close_record", None)
    if not callable(getter):
        return None
    try:
        from execution.broker_call import call_broker

        record = await call_broker(getter, str(position_ref))
    except Exception as exc:
        logger.warning("close record for %s could not be read: %s", position_ref, exc)
        return None
    if not isinstance(record, dict) or record.get("gross_pnl") is None:
        return None
    return record


@router.delete(
    "/positions/{position_id}",
    response_model=ClosePositionResponse,
    summary="Close a specific open position",
)
async def close_position(
    position_id: str,
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Close a specific position. Requires: role >= 'trader'."""
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised — cannot close position. The paper trading engine starts automatically on server startup.",
        )

    resolution = await _resolve_account(user.sub)
    # An isolated paper broker physically holds only this caller's positions.
    # A shared venue requires positive database attribution; missing rows or
    # failed queries are not permission to close another trader's position.
    if not resolution.isolated and position_id not in _owned_position_ids(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Position ownership could not be verified for this user",
        )

    from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED

    # CAPTURE THE POSITION BEFORE THE CLOSE, not after.
    # This read used to sit below, next to the ledger call, which meant it ran
    # after the venue had already been told to close. The broker no longer holds
    # the position at that point, so the lookup returned None and the close was
    # posted with symbol/entry_price/side all missing — and
    # `_post_rest_close_to_ledger` refuses to post a close it cannot attribute.
    # The practical effect was that EVERY REST close left its margin reserved and
    # its realised P&L unbooked, while the executor's identical operation released
    # both. The pre-close record is the only place those figures exist.
    _pos_before_close = await _find_open_position(user.sub, position_id)

    try:
        success = await _user_broker_call(user.sub, "close_position", position_id)
    except _StalePriceError as exc:
        # The paper broker refused before booking anything: no current price, or
        # a cross pair with no live quote->USD rate (owner decision 2026-12-07).
        # Not a fault and not an unknown outcome -- the position is still open.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": _price_refusal_code(exc), "message": str(exc), "position_id": position_id},
        ) from None
    if success is False:
        # BaseBroker contract: False means there was no such position to close.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Position not found",
        )
    # A truthy result is not a close: OANDA answers {"status": "rejected"}.
    _require_broker_ack(
        success,
        action="close",
        confirmed=CLOSE_CONFIRMED,
        refused=CLOSE_REFUSED,
        user_sub=user.sub,
        ref=position_id,
    )

    logger.info("Position closed: user=%s position_id=%s", user.sub, position_id)

    # Notify the online learner only with an explicit, finite numeric outcome.
    # A successful close response without realized P&L is UNKNOWN, not zero.
    try:
        _raw_realized = (
            success.get("realized_pnl") if isinstance(success, dict) else getattr(success, "realized_pnl", None)
        )
        _realized = None
        if _raw_realized is not None and not isinstance(_raw_realized, (bool, str, bytes)):
            try:
                _candidate = float(_raw_realized)
                if math.isfinite(_candidate):
                    _realized = _candidate
            except (TypeError, ValueError, OverflowError) as _conv_exc:
                logger.debug("Realized P&L for position %s is not numeric: %s", position_id, _conv_exc)

        if _realized is None:
            logger.info("Skipping online learning for closed position %s: realized P&L unavailable", position_id)
        else:
            import pandas as _pd
            from core.signal_engine import notify_trade_close as _notify_close

            _close_features = _pd.DataFrame(
                [{"position_id": position_id, "user_id": user.sub, "source": "rest_api_close"}]
            )
            _notify_close(_close_features, realized_pnl=_realized, primary_prob=None)
    except Exception as _ol_exc:
        logger.debug("notify_trade_close skipped: %s", _ol_exc)

    # Publish POSITION_CLOSED through the shared event bus so StrategyOrchestra
    # can update its allocation tracking and rebalancer.
    try:
        from core.task_handles import spawn
        from core.event_bus import CH_SYSTEM
        from core.strategy_orchestra import _get_shared_orchestra as _get_orch

        _orch = _get_orch()
        if _orch is not None:
            _event = {
                "type": "POSITION_CLOSED",
                "source": "trading_api",
                "position_id": position_id,
                "user_id": user.sub,
            }
            try:
                spawn(
                    _orch.event_bus.publish(CH_SYSTEM, _event),
                    name=f"position_closed_{position_id}",
                    require_loop=True,
                )
            except RuntimeError:  # nosec B110 — publish is non-fatal without an event loop
                logger.debug("POSITION_CLOSED event not published: no running event loop")
    except Exception as _pc_exc:
        logger.debug("POSITION_CLOSED event publish skipped: %s", _pc_exc)

    if app_state is not None and getattr(app_state, "ws_manager", None) is not None:
        try:
            await app_state.ws_manager.broadcast_to_all(
                {
                    "type": "position_closed",
                    "position_id": position_id,
                    "user_id": user.sub,
                },
                event="position_closed",
            )
        except Exception as ws_exc:
            logger.warning("WebSocket broadcast failed: %s", ws_exc)

    # ── Record the confirmed close in the ledger and the trade row ──────────
    # The position record is read for its entry price, quantity and direction;
    # the exit price and P&L come from the broker's acknowledgement. Nothing here
    # is inferred from the request.
    # The pre-close record, read above. Re-reading here would return None by
    # construction, which is exactly the defect this call site used to have.
    _pos = _pos_before_close
    # The broker's own record of this close, where it keeps one (the paper
    # broker answers a bare True): GROSS P&L and each fee apart. Without it the
    # route has only the venue's single P&L figure, which is posted marked NET —
    # nothing here can split it into gross and fees.
    _rec = await _last_close_record(user.sub, position_id)
    if _rec is not None:
        accounting_state, accounting_error = await _post_rest_close_to_ledger(
            user.sub,
            position_id=position_id,
            closed_quantity=_rec.get("closed_quantity"),
            realized_pnl=_rec.get("gross_pnl"),
            exit_price=_rec.get("exit_price"),
            entry_price=getattr(_pos, "entry_price", None) or getattr(_pos, "open_price", None),
            symbol=getattr(_pos, "symbol", None),
            side=getattr(_pos, "side", None),
            fill_ref=_rec.get("fill_ref"),
            exit_fee=_rec.get("exit_fee"),
            position_entry_fee=_rec.get("position_entry_fee"),
        )
    else:
        accounting_state, accounting_error = await _post_rest_close_to_ledger(
            user.sub,
            position_id=position_id,
            closed_quantity=getattr(_pos, "quantity", None)
            or (success.get("filled_quantity") if isinstance(success, dict) else None),
            realized_pnl=_realized,
            # The venue's exit price or nothing. The pre-close record's
            # `current_price` is the last MARK before the close, not the price it
            # filled at; it was reachable only once `_find_open_position` started
            # returning the record, and a close posted at a guessed exit price
            # looks settled, so nobody looks again.
            exit_price=(
                success.get("exit_price") if isinstance(success, dict) else getattr(success, "exit_price", None)
            ),
            entry_price=getattr(_pos, "entry_price", None) or getattr(_pos, "open_price", None),
            symbol=getattr(_pos, "symbol", None),
            side=getattr(_pos, "side", None),
            exit_fee=(success.get("exit_fee") if isinstance(success, dict) else None),
            pnl_basis="net",
        )
    if accounting_state != "posted":
        logger.error(
            "REST close NOT recorded in the authoritative ledger for user=%s position=%s: %s",
            user.sub,
            position_id,
            accounting_error,
        )

    return {
        "status": "success",
        "position_id": position_id,
        # The broker DID close it; that is what `status` means and the caller
        # acts on it. Whether the books record it is a separate fact and must not
        # be left for the reader to assume.
        "accounting_state": "posted" if accounting_state == "posted" else "unconfirmed",
        "accounting_error": None if accounting_state == "posted" else accounting_error,
    }


@router.delete(
    "/positions",
    response_model=CloseAllResponse,
    summary="Close all open positions",
)
async def close_all_positions(
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Close all open positions. Requires: role >= 'trader'."""
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised — cannot close positions. The paper trading engine starts automatically on server startup.",
        )

    resolution = await _resolve_account(user.sub)

    if resolution.isolated:
        # The account holds this user's positions and nobody else's, so
        # close-all means exactly what it says and cannot reach another book.
        # BaseBroker.close_all_positions swallows per-position failures and
        # returns only what it closed, so "done" is measured, not assumed: the
        # account is read back and anything still open is reported (CLOSE-001).
        # Snapshot the positions BEFORE the close: afterwards the broker no longer
        # holds them, and the entry price needed to release the right margin is
        # gone with them.
        _pre_positions = await _call_on(resolution.broker, "get_positions")
        closed = await _call_on(resolution.broker, "close_all_positions")
        count = len(closed) if isinstance(closed, list) else closed
        try:
            remaining = await _call_on(resolution.broker, "get_positions")
            remaining_ids = [str(getattr(p, "id", None) or getattr(p, "symbol", "?")) for p in (remaining or [])]
        except Exception as exc:
            logger.error("close_all: could not read back positions for user=%s: %s", user.sub, exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"Closed {count} position(s) but could not read the account back — whether any remain "
                    "open is unknown. Check positions before retrying."
                ),
            ) from exc
        if remaining_ids:
            logger.warning("close_all left positions open: user=%s remaining=%s", user.sub, remaining_ids)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"Closed {count} position(s); still open after close-all: {', '.join(remaining_ids)}. "
                    "The reason is unknown — check positions before retrying."
                ),
            )
        logger.info("All own positions closed: user=%s count=%s", user.sub, count)

        # Every confirmed close gets its accounting. close_all_positions returns
        # what it closed; each of those is posted individually so a partial
        # accounting failure is visible per position rather than as one opaque
        # total.
        _acct_states: dict[str, str] = {}
        for _p in _pre_positions or []:
            _pid = str(getattr(_p, "id", "") or "")
            if not _pid:
                continue
            # close_all_positions closes by symbol, so the broker's record of each
            # close is keyed by symbol: gross P&L, exit fee and outstanding entry
            # fee, measured. Without one, the pre-close snapshot is all there is.
            _rec = await _last_close_record(user.sub, getattr(_p, "symbol", None))
            if _rec is not None:
                _st, _err = await _post_rest_close_to_ledger(
                    user.sub,
                    position_id=_pid,
                    closed_quantity=_rec.get("closed_quantity"),
                    realized_pnl=_rec.get("gross_pnl"),
                    exit_price=_rec.get("exit_price"),
                    entry_price=getattr(_p, "entry_price", None),
                    symbol=getattr(_p, "symbol", None),
                    side=getattr(_p, "side", None),
                    fill_ref=_rec.get("fill_ref"),
                    exit_fee=_rec.get("exit_fee"),
                    position_entry_fee=_rec.get("position_entry_fee"),
                )
            else:
                _st, _err = await _post_rest_close_to_ledger(
                    user.sub,
                    position_id=_pid,
                    closed_quantity=getattr(_p, "quantity", None),
                    realized_pnl=getattr(_p, "realized_pnl", None),
                    exit_price=getattr(_p, "current_price", None) or getattr(_p, "exit_price", None),
                    entry_price=getattr(_p, "entry_price", None),
                    symbol=getattr(_p, "symbol", None),
                    side=getattr(_p, "side", None),
                )
            _acct_states[_pid] = _st
            if _st != "posted":
                logger.error(
                    "close_all: position %s closed at the broker but NOT recorded in the ledger: %s",
                    _pid,
                    _err,
                )
        _unposted = sorted(k for k, v in _acct_states.items() if v != "posted")
        return {
            "status": "success",
            "closed_positions": count,
            "accounting_state": "posted" if not _unposted else "unconfirmed",
            "accounting_unrecorded_positions": _unposted,
        }

    # Live single-account venue: the broker's own close_all_positions() would
    # liquidate every other trader's book as well — a destructive cross-user
    # action reachable from the "Close All" button — so close only the positions
    # attributable to this user.
    from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED, CancelOutcome, interpret_broker_ack

    owned = _owned_position_ids(user)
    if not owned:
        return {"status": "success", "closed_positions": 0}

    # Snapshot each position BEFORE closing it. The broker stops holding a
    # position once the close is confirmed, so the entry price, quantity and
    # direction needed to release margin and book realised P&L exist only here.
    # The paper branch below has done this all along; this branch did not do it
    # AND never called `_post_rest_close_to_ledger` at all, so every live
    # close-all left the books untouched — same action, two different accounting
    # outcomes, depending only on which broker was behind it.
    _pre_close: dict[str, Any] = {}
    for pos_id in owned:
        _snapshot = await _find_open_position(user.sub, pos_id)
        if _snapshot is not None:
            _pre_close[pos_id] = _snapshot

    closed = 0
    refused: list[str] = []
    unknown: list[str] = []
    _close_answers: dict[str, Any] = {}
    for pos_id in owned:
        try:
            raw = await _user_broker_call(user.sub, "close_position", pos_id)
        except Exception as exc:
            unknown.append(pos_id)
            logger.warning("close_all: could not close position=%s for user=%s: %s", pos_id, user.sub, exc)
            continue
        outcome = interpret_broker_ack(raw, CLOSE_CONFIRMED, CLOSE_REFUSED)
        if outcome is CancelOutcome.CONFIRMED:
            closed += 1
            _close_answers[pos_id] = raw
        elif outcome is CancelOutcome.REFUSED:
            refused.append(pos_id)
        else:
            unknown.append(pos_id)
    if refused or unknown:
        logger.warning(
            "close_all partially completed: user=%s closed=%d refused=%s unknown=%s",
            user.sub,
            closed,
            refused,
            unknown,
        )
        parts = [f"Closed {closed} of {len(owned)} position(s)."]
        if refused:
            parts.append(f"Refused by the broker: {', '.join(sorted(refused))}.")
        if unknown:
            parts.append(f"Outcome unknown: {', '.join(sorted(unknown))}.")
        parts.append("Check positions before retrying.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY if unknown else status.HTTP_409_CONFLICT,
            detail=" ".join(parts),
        )
    logger.info("Own positions closed: user=%s count=%d", user.sub, closed)

    # Record every CONFIRMED close. A broker-confirmed close that is not posted
    # leaves the venue flat and the books still holding the position — the exact
    # divergence reconciliation exists to catch, and one we can avoid here.
    _acct_states: dict[str, str] = {}
    for pos_id in owned:
        _p = _pre_close.get(pos_id)
        if _p is None:
            _acct_states[pos_id] = "unconfirmed"
            logger.error(
                "close_all(live): position %s was closed but no pre-close record was captured, "
                "so it cannot be attributed in the ledger",
                pos_id,
            )
            continue
        # P&L and exit price come from the venue's close answer, never from the
        # pre-close record: an OPEN position's `realized_pnl` defaults to 0.0 and
        # its `current_price` is the last mark, so posting them books every
        # close as flat at a guessed price. They were reachable only once
        # `_find_open_position` started returning the record; before that every
        # close here was unconfirmed. A bare acknowledgement reports neither, and
        # stays unconfirmed.
        _answer = _close_answers.get(pos_id)

        def _answered(name: str, answer: Any = _answer) -> Any:
            if isinstance(answer, dict):
                return answer.get(name)
            if answer is None or isinstance(answer, (bool, str, int, float)):
                return None
            return getattr(answer, name, None)

        _st, _err = await _post_rest_close_to_ledger(
            user.sub,
            position_id=pos_id,
            closed_quantity=_answered("closed_quantity") or getattr(_p, "quantity", None),
            realized_pnl=_answered("realized_pnl"),
            exit_price=_answered("exit_price"),
            entry_price=getattr(_p, "entry_price", None),
            symbol=getattr(_p, "symbol", None),
            side=getattr(_p, "side", None),
            exit_fee=_answered("exit_fee"),
            # The venue's one P&L figure: nothing here splits it into gross and
            # fees, so it is posted marked NET, as the single close does.
            pnl_basis="net",
        )
        _acct_states[pos_id] = _st
        if _st != "posted":
            logger.error(
                "close_all(live): position %s closed at the broker but NOT recorded in the ledger: %s",
                pos_id,
                _err,
            )
    _unposted = sorted(k for k, v in _acct_states.items() if v != "posted")
    return {
        "status": "success",
        "closed_positions": closed,
        "accounting_state": "posted" if not _unposted else "unconfirmed",
        "accounting_unrecorded_positions": _unposted,
    }


# ---------------------------------------------------------------------------
# Broker acknowledgement (HFX-OMS-011/015, POS-012/013, CLOSE-001)
# ---------------------------------------------------------------------------


def _require_broker_ack(
    result: Any,
    *,
    action: str,
    confirmed: frozenset[str],
    refused: frozenset[str],
    user_sub: str,
    ref: str,
) -> None:
    """Return only when the broker confirmed *action*; otherwise raise.

    The same reading rule as ``cancel_order_for_user``
    (``brokers/cancel_outcome.py``): an explicit refusal is 409 "not confirmed",
    anything unrecognised — ``None``, ``{}``, an unknown status — is 502
    "outcome unknown". Truthiness is never evidence: ``{"success": False}`` and
    OANDA's ``{"status": "rejected"}`` are truthy refusals.
    """
    from brokers.cancel_outcome import CancelOutcome, interpret_broker_ack

    outcome = interpret_broker_ack(result, confirmed, refused)
    if outcome is CancelOutcome.CONFIRMED:
        return
    if outcome is CancelOutcome.REFUSED:
        logger.warning("Broker refused %s: user=%s ref=%s", action, user_sub, ref)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{action.capitalize()} not confirmed by the broker — nothing is known to have changed. "
                "Check the current state before retrying."
            ),
        )
    logger.warning("Unrecognised %s result: user=%s ref=%s type=%s", action, user_sub, ref, type(result).__name__)
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=(
            f"The broker returned no usable {action} result — the outcome is unknown. Do not assume it "
            "took effect; check the current state before retrying."
        ),
    )


def _timeout_unknown(action: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        detail=(
            f"Broker timeout — the {action} outcome is unknown and may or may not have taken effect. "
            "Check the current state before retrying."
        ),
    )


# ---------------------------------------------------------------------------
# Position modify / partial-close / hedge
# ---------------------------------------------------------------------------

#: Adapters the code PROVES net positions per symbol, as (module, class name).
#: ``PaperTradingBroker`` keys ``positions`` by symbol and its
#: ``_update_position`` reduces, closes or reverses on an opposite-side fill;
#: the OANDA adapters sum an instrument's long and short legs into one net
#: position (``brokers/oanda.py::OANDABroker.get_positions``: "Hedged accounts
#: are netted"). ``brokers.oanda.AsyncOANDAConnector`` is ``OANDABroker``.
#: Any other adapter is unclassified here and its hedge behaviour is unchanged.
_NETTING_VENUE_CLASSES: tuple[tuple[str, str], ...] = (
    ("brokers.paper_trading", "PaperTradingBroker"),
    ("brokers.oanda", "OANDABroker"),
    ("brokers.oanda", "OANDAConnector"),
    ("brokers.oanda_broker", "OandaBroker"),
    ("brokers", "OANDABroker"),
)


def _venue_nets_positions(broker: Any) -> bool:
    """True when *broker* is an adapter that nets positions per symbol.

    On such a venue an equal-and-opposite "hedge" order opens no second leg:
    it closes the position it was meant to protect. Classified by type only —
    never by probing an attribute, which a mock or a partial adapter answers
    truthily.
    """
    if broker is None:
        return False
    import importlib

    for module_name, class_name in _NETTING_VENUE_CLASSES:
        try:
            cls = getattr(importlib.import_module(module_name), class_name, None)
        except Exception as exc:  # an adapter whose dependency is absent cannot be the broker
            logger.debug("netting-venue class %s.%s not importable: %s", module_name, class_name, exc)
            continue
        if isinstance(cls, type) and isinstance(broker, cls):
            return True
    return False


@router.patch(
    "/positions/{position_id}",
    summary="Modify stop-loss, take-profit, or trailing stop on an open position",
)
async def modify_position(
    position_id: str,
    req: ModifyPositionRequest,
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Modify SL/TP/trailing-stop on an open position. Requires: role >= 'trader'."""
    _check_kill_switch()
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised.",
        )

    resolution = await _resolve_account(user.sub)
    broker = resolution.broker
    if not resolution.isolated:
        raise HTTPException(status_code=403, detail="This operation requires an isolated user account")
    modify_fn = getattr(broker, "modify_position", None)
    if modify_fn is None:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Connected broker does not support position modification.",
        )

    # A stop moved on an *open* position is the same risk decision as a stop moved on an order, and
    # this route was one stop short of the gate: it checked the kill switch and the broker's answer and
    # nothing in between, so `PATCH /positions/{id}` could widen a stop past the per-position ceiling
    # that `PATCH /orders/{id}` refuses. The venue's own field is `trailing_stop` (a distance in price
    # units) and the gate's is `trailing_distance`, so the key is mapped rather than renamed.
    #
    # `take_profit` is not forwarded, and the partial-close route is not gated at all: both can only
    # reduce what is at risk, and a guard that refuses a risk *reduction* is over-refusal wearing a
    # safety badge.
    position_changes = {
        key: value
        for key, value in (("stop_loss", req.stop_loss), ("trailing_distance", req.trailing_stop))
        if value is not None
    }
    position_gates: list[dict[str, Any]] = []
    if position_changes:
        await _run_modify_risk_check(
            user.sub, position_id, position_changes, position_gates, broker, position_route=True
        )

    try:
        result = await asyncio.wait_for(
            _call_on(
                broker,
                "modify_position",
                position_id,
                stop_loss=req.stop_loss,
                take_profit=req.take_profit,
                trailing_stop=req.trailing_stop,
            ),
            timeout=10.0,
        )
    except TimeoutError as exc:
        # A stop moved by the venue and never acknowledged is worse than a refused stop: the position
        # now has a protective level nobody measured. Same rule as the order-modify route.
        _latch_on_venue_fault(resolution, position_id, exc, "position modification")
        raise _timeout_unknown("position modification") from None
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Position not found in your account.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _latch_on_venue_fault(resolution, position_id, exc, "position modification")
        logger.exception("modify_position failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Broker operation failed.") from exc

    from brokers.cancel_outcome import MODIFY_CONFIRMED, MODIFY_REFUSED

    try:
        _require_broker_ack(
            result,
            action="position modification",
            confirmed=MODIFY_CONFIRMED,
            refused=MODIFY_REFUSED,
            user_sub=user.sub,
            ref=position_id,
        )
    except HTTPException as ack_exc:
        _latch_on_unreadable_ack(resolution, position_id, ack_exc, "position modification")
        raise

    logger.info(
        "Position modified: user=%s position_id=%s sl=%s tp=%s trail=%s",
        user.sub,
        position_id,
        req.stop_loss,
        req.take_profit,
        req.trailing_stop,
    )
    return result if isinstance(result, dict) else {"status": "ok", "position_id": position_id}


@router.post(
    "/positions/{position_id}/partial-close",
    summary="Partially close an open position by lot size",
)
async def partial_close_position(
    position_id: str,
    req: PartialCloseRequest,
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Close a portion of an open position. Requires: role >= 'trader'."""
    _check_kill_switch()
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised.",
        )

    resolution = await _resolve_account(user.sub)
    broker = resolution.broker
    if not resolution.isolated:
        raise HTTPException(status_code=403, detail="This operation requires an isolated user account")
    partial_fn = getattr(broker, "partial_close_position", None)
    if partial_fn is None:
        # Fallback: close full position if broker doesn't support partial close
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Connected broker does not support partial position close.",
        )

    # Read the position BEFORE the broker mutates it: afterwards the original
    # entry price and full size needed for the accounting are gone.
    _pre_target = await _find_open_position(user.sub, position_id)

    try:
        result = await asyncio.wait_for(
            _call_on(broker, "partial_close_position", position_id, req.quantity),
            timeout=10.0,
        )
    except TimeoutError as exc:
        # A partial close that may or may not have landed changes the *size* of the exposure, which
        # is the input every later ceiling check uses.
        _latch_on_venue_fault(resolution, position_id, exc, "partial close")
        raise _timeout_unknown("partial close") from None
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Position not found in your account.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _latch_on_venue_fault(resolution, position_id, exc, "partial close")
        logger.exception("partial_close_position failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Broker operation failed.") from exc

    from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED

    try:
        _require_broker_ack(
            result,
            action="partial close",
            confirmed=CLOSE_CONFIRMED,
            refused=CLOSE_REFUSED,
            user_sub=user.sub,
            ref=position_id,
        )
    except HTTPException as ack_exc:
        _latch_on_unreadable_ack(resolution, position_id, ack_exc, "partial close")
        raise

    logger.info(
        "Partial close: user=%s position_id=%s quantity=%s",
        user.sub,
        position_id,
        req.quantity,
    )

    # ── Record the partial close ────────────────────────────────────────────
    # A partial close releases only the margin of the quantity closed, and books
    # only that portion's realised P&L. The position record was captured ABOVE,
    # before the broker mutated it, so the full size and entry price are still
    # available here; the closed quantity is the request it was given and the
    # exit price is the position's current mark at the moment of the fill.
    #
    # Everything posted here must be MEASURED. The previous version posted
    # `req.quantity` — the amount the caller asked to close — and fell back to the
    # position's MARK when the broker reported no exit price. Two invented figures
    # in the authoritative books: a size nobody confirmed as filled and a price
    # nobody traded at. Where the broker does not report them the close is now
    # reported `unconfirmed` and reconciled, which is the honest outcome; a
    # plausible-looking guess is worse, because it settles.
    _measured_qty = (
        result.get("closed_quantity", result.get("filled_quantity"))
        if isinstance(result, dict)
        else getattr(result, "closed_quantity", None)
    )
    _measured_exit = result.get("exit_price") if isinstance(result, dict) else getattr(result, "exit_price", None)
    _measured_pnl = result.get("realized_pnl") if isinstance(result, dict) else getattr(result, "realized_pnl", None)

    def _field(name: str) -> Any:
        return result.get(name) if isinstance(result, dict) else getattr(result, name, None)

    # GROSS P&L and each fee, where the broker reports them apart (the paper
    # broker does). Its `realized_pnl` is NET of both fees; posting it with no fee
    # line hid the fees inside the P&L. A broker that reports only that one
    # figure is posted marked NET.
    _gross = _field("gross_pnl")
    _basis = "gross" if _gross is not None else "net"
    _pst, _perr = await _post_rest_close_to_ledger(
        user.sub,
        position_id=position_id,
        closed_quantity=_measured_qty,
        realized_pnl=_gross if _gross is not None else _measured_pnl,
        exit_price=_measured_exit,
        exit_fee=_field("exit_fee"),
        position_entry_fee=_field("position_entry_fee"),
        pnl_basis=_basis,
        entry_price=getattr(_pre_target, "entry_price", None),
        symbol=getattr(_pre_target, "symbol", None),
        side=getattr(_pre_target, "side", None),
        # Two equal-sized partial closes on one position share an order_ref AND a
        # quantity, so the ledger used to deduplicate the second against the
        # first and drop its release. The broker's own per-fill id is what makes
        # them distinct.
        fill_ref=(result.get("fill_ref") if isinstance(result, dict) else getattr(result, "fill_ref", None)),
    )
    if _pst != "posted":
        logger.error(
            "Partial close NOT recorded in the ledger for user=%s position=%s: %s",
            user.sub,
            position_id,
            _perr,
        )

    if isinstance(result, dict):
        result = dict(result)
    else:
        result = {"status": "ok", "position_id": position_id, "closed_quantity": req.quantity}
    result["accounting_state"] = "posted" if _pst == "posted" else "unconfirmed"
    result["accounting_error"] = None if _pst == "posted" else _perr
    return result


@router.post(
    "/positions/{position_id}/hedge",
    summary="Open a hedge (opposite-side) order for an existing position",
)
async def hedge_position(
    position_id: str,
    user: TokenPayload = Depends(require_role("trader")),
    # The same KYC and order rate limit as POST /orders: a hedge is a new order,
    # and it counts against the same per-user order budget.
    _kyc: TokenPayload = Depends(require_kyc),
    _rl: None = Depends(_order_rate_limit_dep),
    idempotency_key: str | None = Header(
        None,
        alias="Idempotency-Key",
        max_length=200,
        description=(
            "Optional but REQUIRED for live execution by the safety kernel. A hedge "
            "is a new order and is claimed, admitted and journalled exactly like one; "
            "send a unique value per intended hedge so a retry cannot double the book."
        ),
    ),
) -> Any:
    """Place an equal-and-opposite order to hedge an open position.

    Requires: role >= 'trader', KYC (``require_kyc``) and the order rate limit
    (``_order_rate_limit_dep``) -- the same dependencies as ``POST /orders``, so
    a caller refused there with 403/429 is refused here with the same answer.

    The side comes from ``core.side.normalise_side``: ``brokers.base.Position``
    stores ``OrderSide.BUY``, whose ``str()`` is ``"OrderSide.BUY"``, and the
    previous ``str(side).lower() in ("long", "buy")`` read that as short and
    hedged a LONG with another BUY. A position whose side is not recognised is
    refused (409) rather than guessed. The broker's answer is read by
    ``_record_fill`` exactly as for ``POST /orders``: a rejection is 400, an
    unverifiable fill is 502 "outcome unknown", an accepted-but-unfilled order
    is 202 with its status, and only a verified fill is ``"ok"`` (or
    ``"partial"``).
    """
    from core.side import UnknownSideError, normalise_side

    _check_kill_switch()
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised.",
        )

    # On a NETTING venue an opposite-side order closes the position instead of
    # hedging it, and this route reported the close as "ok" -- the caller
    # believed they held two offsetting legs while the venue held none (owner
    # decision 2026-11-24). Refused here, before any broker call (the position
    # read included), the idempotency claim or a ledger posting. Classified on
    # the account the order would execute on, not the shared broker.
    _resolution = await _resolve_account(user.sub)
    if _venue_nets_positions(getattr(_resolution, "broker", None)):
        logger.warning("Hedge refused on a netting venue: user=%s position_id=%s", user.sub, position_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Hedging is not available on a netting venue: an opposite order would close the "
                "position, not hedge it. Close the position instead."
            ),
        )

    # Fetch the position to mirror
    positions = await _user_broker_call(user.sub, "get_positions")
    target = next((p for p in positions if str(p.id) == position_id), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Position not found.") from None

    try:
        position_side = normalise_side(getattr(target, "side", None))
    except UnknownSideError:
        logger.error(
            "Hedge refused: position %s has unrecognised side %r (user=%s)",
            position_id,
            getattr(target, "side", None),
            user.sub,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Position side is not recognised; refusing to guess the hedge direction.",
        ) from None
    hedge_side = "sell" if position_side == "BUY" else "buy"
    hedge_qty = float(getattr(target, "quantity", getattr(target, "size", 0)))
    if hedge_qty <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Position has zero size.") from None

    hedge_order = OrderRequest(
        symbol=target.symbol,
        side=hedge_side,
        quantity=hedge_qty,
        order_type="market",
        price=None,
        stop_price=None,
        stop_loss=None,
        take_profit=None,
        trailing_distance=None,
        comment=None,
    )
    # ── The same pre-trade gates as any other order ──────────────────────────
    # This route used to call `_route_to_broker()` and `_record_fill()` directly,
    # skipping the subscription, kill-switch, pause, synthetic-source, live
    # deployment and authority gates, the idempotency claim, the safety kernel,
    # order validation, the risk manager, the CVaR gate, the compliance log, the
    # durable order-intent journal and the decision ledger. A hedge is a NEW
    # exposure: doubling a book on the opposite side is a trade, and treating it
    # as an afterthought on an existing position let it reach a live venue with
    # none of the controls an ordinary order must clear. It now shares the exact
    # lifecycle, so the two routes cannot drift again.
    placed = await place_order_for_user(
        hedge_order,
        user,
        idempotency_key=idempotency_key,
        source=f"api.trading.hedge_position:{position_id}",
    )
    placed_status = str(placed.get("status") or "")
    if placed_status == "uncertain":
        raise OrderOutcomeUnknown(
            detail=(
                "The hedge order was sent but its fill could not be verified, so its outcome is "
                "unknown: do not hedge again until the position has been checked."
            ),
        )
    logger.info(
        "Hedge %s: user=%s position_id=%s hedge_side=%s qty=%s filled=%s",
        placed_status,
        user.sub,
        position_id,
        hedge_side,
        hedge_qty,
        placed.get("filled_quantity"),
    )
    if placed_status not in ("success", "partial"):
        # Accepted by the venue but not (yet) filled: say so, never "ok".
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=jsonable_encoder(
                {"status": placed_status, "hedge_order": placed, "hedged_position_id": position_id}
            ),
        )
    return {
        "status": "ok" if placed_status == "success" else "partial",
        "hedge_order": placed,
        "hedged_position_id": position_id,
    }


# ---------------------------------------------------------------------------
# Order cancel / modify
# ---------------------------------------------------------------------------


async def cancel_order_for_user(order_id: str, user_sub: str) -> dict[str, Any]:
    """Cancel ``order_id`` on the caller's own account; return only on a confirmed cancel.

    Shared by ``DELETE /orders/{id}`` and the GraphQL ``cancelOrder`` mutation so
    the two cannot drift. A cancellation is reported only when the broker
    confirmed it (HFX-OMS-016/017): ``False`` is "not cancelled" (409), ``None``
    or any unrecognised result is "unknown" (502), and a timeout is "unknown" too
    (504) — in every non-confirmed case the order may still be working and the
    caller is told to check its status rather than assume it is gone.
    """
    from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

    _check_kill_switch()
    if not app_state or (not app_state.broker and not (await _resolve_account(user_sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised — order not cancelled.",
        )

    resolution = await _resolve_account(user_sub)
    broker = resolution.broker
    if not resolution.isolated:
        raise HTTPException(status_code=403, detail="This operation requires an isolated user account")
    cancel_fn = getattr(broker, "cancel_order", None)
    if cancel_fn is None:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Connected broker does not support order cancellation.",
        )

    try:
        result = await asyncio.wait_for(
            (
                asyncio.to_thread(cancel_fn, order_id)
                if not asyncio.iscoroutinefunction(cancel_fn)
                else cancel_fn(order_id)
            ),
            timeout=10.0,
        )
    except TimeoutError as exc:
        # The 504 text tells the caller the order "may still be working". If it is working, it can
        # fill, and the position behind it is exactly the thing the gates need to know about — so the
        # platform is told in the same breath the caller is.
        _latch_on_venue_fault(resolution, order_id, exc, "cancellation")
        logger.warning("cancel_order timed out: user=%s order_id=%s (outcome unknown)", user_sub, order_id)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=(
                "Broker timeout — the cancellation outcome is unknown and the order may still be "
                "working. Check its status before retrying."
            ),
        ) from None
    except Exception as exc:
        _latch_on_venue_fault(resolution, order_id, exc, "cancellation")
        logger.exception("cancel_order failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Broker operation failed.") from exc

    outcome = interpret_cancel_result(result)
    if outcome is CancelOutcome.CONFIRMED:
        logger.info("Order cancelled: user=%s order_id=%s", user_sub, order_id)
        return {"status": "cancelled", "order_id": order_id}
    if outcome is CancelOutcome.NOT_CANCELLED:
        logger.warning("Broker did not confirm cancel: user=%s order_id=%s", user_sub, order_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cancellation not confirmed by the broker — the order may still be working "
                "(or may already have filled). Check its status before retrying."
            ),
        )
    logger.warning("Unrecognised cancel result: user=%s order_id=%s type=%s", user_sub, order_id, type(result).__name__)
    # Not a refusal, which the branch above returns 409 for: this is an answer that cannot be read,
    # and a cancel that landed on a partially filled order changes exposure.
    _latch_exposure_unknown(
        resolution, order_id, f"the broker's cancellation answer was not readable: {type(result).__name__}"
    )
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=(
            "The broker returned no usable cancellation result — the outcome is unknown. Do not "
            "assume the order was cancelled; check its status before retrying."
        ),
    )


@router.delete(
    "/orders/{order_id}",
    summary="Cancel a pending or open order",
)
async def cancel_order(
    order_id: str,
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Cancel a pending order. Requires: role >= 'trader'.

    Returns 200 only when the broker confirmed the cancellation; 409 when it
    refused; 502/504 when the outcome is unknown.
    """
    return await cancel_order_for_user(order_id, user.sub)


def _latch_exposure_unknown(resolution: Any, ref: str, why: str) -> None:
    """Say to the risk managers: what this account is exposed to is no longer known.

    ``execution/trade_executor.py`` and ``core/position_reconciler.py`` already treat "I could not
    confirm the position state" as a reason to call ``mark_position_state_unknown``, after which the
    gates refuse until a reconciliation disagrees with the venue. A venue call whose answer never
    arrived is the same epistemic situation wearing a different error string — which is why the order
    modify, the position modify, the partial close and the cancel all come through here:
    ``execution/async_engine.py::modify_order`` is cancel-and-replace under a new uuid, so a timeout
    can leave either the old ticket or a new one live, and a 502 can follow a change the venue did
    apply before faulting on the way back.

    Answering 504/502 tells the *caller* not to assume. It does nothing for the *platform*: without
    this latch the next submit or modify is sized against an exposure nobody has measured, and the
    route that refuses on "position state unknown" would be reading a latch that its own failure
    path never sets. Both managers are marked because ``_run_modify_risk_check`` consults the platform
    manager and the account's own disjunctively — marking only one would be marking the wrong one for
    half the deployments.

    Best-effort by construction: it runs inside an exception path, and a failure to latch must not
    displace the 504/502 the caller is owed.
    """
    managers: list[Any] = []
    if app_state is not None:
        managers.append(getattr(app_state, "risk_manager", None))
    managers.append(getattr(getattr(resolution, "broker", None), "_personal_risk_manager", None))
    seen: set[int] = set()
    for manager in managers:
        if manager is None or id(manager) in seen:
            continue
        seen.add(id(manager))
        latch = getattr(manager, "mark_position_state_unknown", None)
        if not callable(latch):
            logger.error(
                "latch_exposure_unknown: %s left an unconfirmed outcome (%s) and the risk manager "
                "exposes no position-state latch — subsequent orders are NOT being refused on this account.",
                ref,
                why,
            )
            continue
        try:
            latch(f"{ref} outcome unconfirmed: {why}")
        except Exception as latch_exc:
            logger.error(
                "latch_exposure_unknown: could not latch position state for %s after %s: %s",
                ref,
                why,
                latch_exc,
            )


def _latch_on_venue_fault(resolution: Any, ref: str, exc: BaseException, action: str) -> None:
    """Latch a venue call that produced no answer — and only one that produced no answer.

    The two shapes that mean "nothing moved" are deliberately excluded. A ``HTTPException`` with a 4xx
    is the venue *answering* "no" (a rejected ticket, a bad tick size), after which the exposure is
    where it was; a 404 from a `KeyError` or a 422 from a `ValueError` is the same kind of reply.
    Latching on those would refuse the account's next unrelated order because one request was
    malformed — over-refusal is a bug, and it is the kind a green suite hides, so it is asserted
    against in `tests/integration/test_modify_order_fault_injection.py` rather than only meant.

    A ``TimeoutError`` here is either the route's own 10 s ceiling or a client that raised it, and in
    both cases the venue may have applied the change.
    """
    if isinstance(exc, HTTPException):
        code = int(getattr(exc, "status_code", 500) or 500)
        if 400 <= code < 500:
            return
    if isinstance(exc, TimeoutError):
        why = f"the broker did not answer the {action} request within 10s"
    else:
        why = f"the broker's {action} call raised {type(exc).__name__} after receiving the ticket"
    _latch_exposure_unknown(resolution, ref, why)


def _latch_on_unreadable_ack(resolution: Any, ref: str, ack_exc: HTTPException, action: str) -> None:
    """Latch an ack that was neither a confirmation nor a refusal.

    `_require_broker_ack` raises 409 for an explicit refusal — an answer, so nothing moves and nothing
    latches — and 502 for anything unreadable (`{}`, `None`, `{"status": "ok_maybe"}`). The second one
    arrives *after* the venue held the ticket, which is the definition of an unmeasured exposure.
    """
    if int(getattr(ack_exc, "status_code", 0) or 0) == status.HTTP_409_CONFLICT:
        return
    _latch_exposure_unknown(resolution, ref, f"the broker's {action} answer was not a confirmation: {ack_exc.detail}")


async def _position_is_not_the_callers(broker: Any, position_id: str) -> bool:
    """True only when the venue's own book says *position_id* is not there.

    Conservative by design: an unreadable book, or one where the id matches nothing but the exposure
    could still be the symbol-keyed fallback the gate itself accepts, is not an ownership answer —
    and a wrong 404 ("that is not yours") sent to someone looking at their own position teaches them
    to re-send a request that would have moved real risk. So every uncertainty returns False and the
    caller keeps the refusal the gate already produced.
    """
    if not hasattr(broker, "get_positions"):
        return False
    try:
        positions = list(await _call_on(broker, "get_positions") or [])
    except HTTPException:
        return False
    except Exception as exc:  # a failed read says nothing about ownership
        logger.debug("modify ownership probe: get_positions failed: %s", exc)
        return False
    if any(str(getattr(posit, "id", "") or "") == str(position_id) for posit in positions):
        return False
    # One position on the account is the fallback the gate accepts as "this is the exposure";
    # refusing with 404 there would contradict the check we are standing in front of.
    return len(positions) != 1


async def _run_modify_risk_check(
    user_sub: str,
    order_id: str,
    changes: dict[str, Any],
    gates: list[dict[str, Any]],
    broker: Any,
    *,
    position_route: bool = False,
) -> None:
    """Measure the POST-MODIFY shape against the same limits that sized it on the way in.

    Moving a stop, resizing, or trailing an exposure are all risk decisions, and until now the route
    checked the kill switch, the account isolation, broker support, and the broker's answer — and
    nothing in between, so `quantity` could be multiplied or a stop dragged to zero risk with no
    ceiling consulted (`RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER`). `check_modify_order`
    existed, was tested, and had no caller: a method that nothing calls is decoration.

    Three refusals, each with its own reason, all of them refusing rather than guessing:

    * **exposure state unknown** — the reconciler's latch (`position_state_unknown`) says broker
      positions have not been authoritatively reconciled, so there is no trustworthy entry price or
      size to measure against;
    * **notional** — a quantity increase goes through `can_open_position`, the identical
      per-position cap the submit path applies, so a modify cannot smuggle in a size the open gate
      would have refused;
    * **stop distance** — a widened or newly-set stop goes through `check_modify_order`, which
      carries the config-tightened, grant-widened ceiling.

    Deliberately *not* consulted: an in-memory position registry fed by a fill callback. Such a list
    is per-process, evaporates on restart, and diverges between workers, so on a multiworker
    deployment it would refuse real exposures or permit invented ones. The broker's own
    `get_positions()` is the same authority `core/position_reconciler.py` installs, and a modify
    that cannot find its exposure there is refused (503) rather than waved through as unmeasurable.
    """
    import math

    resolution = await _resolve_account(user_sub)
    try:
        risk_manager = await _risk_authority_for(resolution, gates)
    except HTTPException as exc:
        if (
            position_route
            and exc.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            and await _position_is_not_the_callers(broker, order_id)
        ):
            # Ownership outranks "the platform cannot measure this": a 503 to somebody probing
            # another account's position id confirms that the request reached a risk gate and hides
            # the one true fact — the id is not in their book. `DELETE /positions/{id}` and the
            # partial-close route answer 404 for exactly that case, so this is the module's existing
            # convention applied to the route that had not had it yet. The refusal is still recorded
            # in `gates`, with both reasons, because the audit trail is read by the person who has to
            # decide whether the gate worked.
            reason = "Position not found in your account."
            gates.append(
                {
                    "gate": "modify_position_lookup",
                    "decision": "refuse",
                    "reason": f"{reason} (the risk authority also refused: {exc.detail})",
                }
            )
            raise HTTPException(status_code=404, detail=reason) from None
        raise

    # The ceiling comes from the account's own manager; the *certainty* about positions does not.
    # `core/position_reconciler.py` and `execution/trade_executor.py` latch
    # `mark_position_state_unknown` on the manager they were constructed with -- the platform's --
    # while `_risk_authority_for` swaps in a lazily built per-broker manager for isolated accounts.
    # Asking only the swapped-in instance would therefore ask an object the reconciler has never
    # spoken to, whose latch is permanently clean, and the refusal this gate exists to make during a
    # reconnect would never arrive on exactly the accounts that trade through it. Both are consulted;
    # either one's "unknown" is enough to stop.
    probe_targets = [risk_manager]
    platform_manager = getattr(app_state, "risk_manager", None) if app_state is not None else None
    if platform_manager is not None and platform_manager is not risk_manager:
        probe_targets.append(platform_manager)

    state_probe = getattr(probe_targets[0], "position_state_unknown", None)
    if callable(state_probe):
        unknown = False
        why = ""
        for target in probe_targets:
            probe = getattr(target, "position_state_unknown", None)
            if not callable(probe):
                continue
            answer = probe()
            if isinstance(answer, bool):
                target_unknown, target_reason = answer, ""
            elif isinstance(answer, tuple) and len(answer) in (1, 2) and isinstance(answer[0], bool):
                target_unknown = answer[0]
                target_reason = answer[1] if len(answer) > 1 else ""
            else:
                # "I cannot read the answer" is not "the exposure is reconciled". Unpacking a shape this
                # gate does not recognise would raise TypeError and reach the caller as a 500 — refusing
                # for the right reason by accident, and naming no object. So it is a refusal with a
                # sentence attached, the same way every other uncertainty here is handled.
                target_unknown = True
                target_reason = f"the risk manager answered {type(answer).__name__}, not (bool, str)"
            if target_unknown:
                unknown, why = True, target_reason or ""
                break
        if unknown:
            reason = f"Modify refused: position state is unknown ({why or 'not reconciled'})"
            gates.append({"gate": "modify_position_state", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=reason)
        gates.append(
            {
                "gate": "modify_position_state",
                "decision": "permit",
                "reason": "broker positions are reconciled, so the exposure can be measured",
            }
        )
    else:  # pragma: no cover - a manager without the latch is not this app's RiskManager
        gates.append(
            {
                "gate": "modify_position_state",
                "decision": "refuse",
                "reason": "Modify refused: the risk manager in force exposes no position-state latch",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Modify refused: risk manager cannot report position-state certainty",
        )

    positions: list[Any] = []
    if hasattr(broker, "get_positions"):
        positions = list(await _call_on(broker, "get_positions") or [])

    # Which exposure is this order? Match by position id first; fall back to a *unambiguous* symbol
    # match because brokers differ in whether they stamp position id with the order id at all. Two
    # candidates for one symbol is a coin flip, so it is a refusal, not a pick.
    record = None
    if hasattr(broker, "get_order"):
        try:
            record = await _call_on(broker, "get_order", order_id)
        except HTTPException:
            record = None
    symbol = str(getattr(record, "symbol", "") or "")

    position = next((p for p in positions if str(getattr(p, "id", "") or "") == str(order_id)), None)
    if position is None:
        # Many venues key positions by symbol and stamp no order id at all, so the fallback is the
        # common path rather than the exotic one. It is allowed exactly once: a symbol taken from the
        # order record, or a single position on the account. Anything looser is a guess about which
        # exposure a stop belongs to, and a guess here moves somebody's real risk.
        by_symbol = [p for p in positions if symbol and str(getattr(p, "symbol", "") or "") == symbol]
        candidates = by_symbol if symbol else list(positions)
        if len(candidates) == 1:
            position = candidates[0]
        elif len(candidates) > 1:
            where = f" on {symbol}" if symbol else ""
            reason = (
                f"Modify refused: {len(candidates)} open positions{where} and order {order_id} "
                "identifies none of them — moving a stop here would be guessing which exposure it protects"
            )
            gates.append({"gate": "modify_position_lookup", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)
    if position is not None:
        symbol = symbol or str(getattr(position, "symbol", "") or "")
    elif position_route:
        # The exposure this request names is not in the caller's book, so the honest answer is the
        # ownership answer. Left unstated, the next gate produces 503 "no entry price for this
        # exposure, so the new stop's risk cannot be measured" — an accurate description of the
        # platform's difficulty, offered to a person who is not entitled to the position at all, and
        # it tells them the id reached a risk gate. `DELETE /positions/{id}` and the partial-close
        # route answer 404 here; the order route keeps 503, where an unidentified exposure really is
        # a measurement problem rather than an ownership claim.
        reason = "Position not found in your account."
        gates.append({"gate": "modify_position_lookup", "decision": "refuse", "reason": reason})
        raise HTTPException(status_code=404, detail=reason) from None

    # The size gate answers one question only: is *this modify* changing the size, and if so does the
    # new size still fit? Inferring a quantity from the position and re-checking it would refuse a
    # stop-only change for want of a reference price — a 503 about arithmetic on a request that did
    # not touch size. The open path already measured this notional; the modify path measures the
    # delta, which is the only new risk a modify can introduce besides a moved stop.
    requested_qty = changes.get("quantity")
    new_qty: float | None = None
    if requested_qty is not None:
        try:
            new_qty = float(requested_qty)
        except (TypeError, ValueError):
            new_qty = None
        if new_qty is None or not math.isfinite(new_qty) or new_qty <= 0:
            reason = f"Modify refused: quantity {requested_qty!r} is not a positive finite number"
            gates.append({"gate": "modify_size_gate", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=reason)
        ref_price = changes.get("price")
        if ref_price is None:
            ref_price = getattr(record, "price", None)
        try:
            ref_price = float(ref_price) if ref_price is not None else _order_reference_price(symbol)
        except (TypeError, ValueError):
            ref_price = 0.0
        if not (math.isfinite(ref_price) and ref_price > 0) and symbol and hasattr(broker, "get_market_price"):
            try:
                ref_price = float(await _call_on(broker, "get_market_price", symbol))
            except Exception:
                ref_price = 0.0
        if not (math.isfinite(ref_price) and ref_price > 0):
            reason = "Modify refused: no reference price, so the resized notional cannot be verified"
            gates.append({"gate": "modify_size_gate", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=reason)
        notional = abs(new_qty) * ref_price
        ok, size_reason = risk_manager.can_open_position(notional)
        if not ok:
            reason = f"Risk check failed: {size_reason}"
            gates.append(
                {
                    "gate": "modify_size_gate",
                    "decision": "refuse",
                    "reason": f"post-modify notional {notional:.2f} — {reason}",
                }
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason) from None
        gates.append(
            {
                "gate": "modify_size_gate",
                "decision": "permit",
                "reason": f"post-modify notional {notional:.2f} is within the per-position limit",
            }
        )

    # Stop-distance gate: what a widened stop actually costs, at the size the order will have.
    new_stop = changes.get("stop_loss")
    trailing = changes.get("trailing_distance")
    current_stop = getattr(position, "stop_loss", None) if position is not None else None
    stop_to_measure = new_stop
    if stop_to_measure is None and (trailing is not None or new_qty is not None):
        stop_to_measure = current_stop

    if stop_to_measure is not None or trailing is not None:
        distance: float | None = None
        if trailing is not None:
            # A trailing distance is already stated in price units, measured from the mark -- it is
            # the one input here that needs no entry price, and the one a venue can apply wrongly
            # without anyone noticing, so it is measured even when nothing else moved.
            distance = abs(float(trailing))
        else:
            # Entry, in order of authority: the exposure the reconciler agrees exists, then the
            # order's own limit price, then the venue's mark. Falling through all three is a refusal
            # (below), never a pass -- but stopping at "no position" would refuse the ordinary case
            # of setting a first stop on a resting order, which has no position to reference yet.
            entry: float | None = None
            for candidate in (
                getattr(position, "entry_price", None) if position is not None else None,
                getattr(record, "price", None),
                _order_reference_price(symbol) if symbol else None,
            ):
                try:
                    value = float(candidate) if candidate is not None else None
                except (TypeError, ValueError):
                    value = None
                if value is not None and math.isfinite(value) and value > 0:
                    entry = value
                    break
            if entry is None and symbol and hasattr(broker, "get_market_price"):
                # Last authority before refusing: the venue's own mark. Asked of the broker rather
                # than assumed because a price engine that is down is not a reason to wave a stop
                # through, and a broker that is up can answer this directly.
                try:
                    mark = float(await _call_on(broker, "get_market_price", symbol))
                    if math.isfinite(mark) and mark > 0:
                        entry = mark
                except (TypeError, ValueError, HTTPException):
                    entry = None
            anchor = new_stop if new_stop is not None else stop_to_measure
            if entry is not None and anchor is not None:
                try:
                    distance = abs(entry - float(anchor))
                except (TypeError, ValueError):
                    distance = None
        if distance is None or not math.isfinite(distance):
            reason = (
                "Modify refused: no entry price for this exposure, so the new stop's risk cannot be "
                "measured against the position-size limit"
            )
            gates.append({"gate": "modify_stop_risk_gate", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=reason)

        account_info = await _call_on(broker, "get_account_info")

        def _acct(key: str) -> float | None:
            try:
                raw = account_info.get(key) if hasattr(account_info, "get") else getattr(account_info, key, None)
                val = float(raw)
            except (TypeError, ValueError, AttributeError):
                return None
            return val if math.isfinite(val) else None

        equity = _acct("equity")
        balance = _acct("balance")
        if equity is None:
            equity = balance
        if balance is None:
            balance = equity
        lots = new_qty if new_qty is not None else float(getattr(position, "quantity", 0.0) or 0.0)
        if equity is None or balance is None or balance <= 0 or lots <= 0:
            reason = (
                f"Modify refused: account state unreadable (equity={equity}, balance={balance}, "
                f"quantity={lots}) — the modified stop's risk cannot be measured"
            )
            gates.append({"gate": "modify_stop_risk_gate", "decision": "refuse", "reason": reason})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=reason)

        allowed, why = risk_manager.check_modify_order(
            current_equity=equity,
            new_stop_loss_distance=distance,
            lots=lots,
            account_balance=balance,
            # 1.0, stated rather than defaulted: the tracker's normalised convention is
            # "price distance × units = account currency", while `check_modify_order`'s own default
            # is 10.0 (a forex pip value). Two bodies, two defaults — passing it here is what keeps
            # the answer the same whichever branch the tracker's presence selects.
            pip_value=1.0,
        )
        if not allowed:
            reason = f"Risk check failed: {why}"
            gates.append(
                {
                    "gate": "modify_stop_risk_gate",
                    "decision": "refuse",
                    "reason": f"stop distance {distance:.5f} at {lots:g} units — {reason}",
                }
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason) from None
        gates.append(
            {
                "gate": "modify_stop_risk_gate",
                "decision": "permit",
                "reason": f"stop distance {distance:.5f} at {lots:g} units stays within the per-position limit",
            }
        )
    else:
        gates.append(
            {
                "gate": "modify_stop_risk_gate",
                "decision": "permit",
                "reason": "no stop is being moved and no size is changing, so there is no new risk to measure",
            }
        )


async def modify_order_for_user(order_id: str, user_sub: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Modify ``order_id`` on the caller's own account; return only on broker confirmation.

    Shared by ``PATCH /orders/{id}`` and the GraphQL ``modifyOrder`` mutation so
    the two cannot drift (HFX-OMS-011/015). Moving a stop is a risk decision: a
    refusal is 409, an unrecognised answer is 502 and a timeout is 504 — in each
    the caller is told the outcome is not confirmed rather than ``{"status": "ok"}``.
    """
    from brokers.cancel_outcome import MODIFY_CONFIRMED, MODIFY_REFUSED

    _check_kill_switch()
    if not app_state or (not app_state.broker and not (await _resolve_account(user_sub)).isolated):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker not initialised — order not modified.",
        )

    resolution = await _resolve_account(user_sub)
    broker = resolution.broker
    if not resolution.isolated:
        raise HTTPException(status_code=403, detail="This operation requires an isolated user account")
    modify_fn = getattr(broker, "modify_order", None)
    if modify_fn is None:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Connected broker does not support order modification.",
        )

    kwargs = {k: v for k, v in changes.items() if v is not None}
    # The risk decision runs against the shape the broker is about to receive, before it receives
    # it. Placement matters: after the 501/403/503 account guards (no point measuring an order this
    # deployment cannot place) and before `modify_fn` (once the broker has the ticket, a refusal is
    # a rollback request, not a guard).
    risk_gates: list[dict[str, Any]] = []
    if kwargs:
        await _run_modify_risk_check(user_sub, order_id, kwargs, risk_gates, broker)
    try:
        result = await asyncio.wait_for(
            (
                asyncio.to_thread(modify_fn, order_id, **kwargs)
                if not asyncio.iscoroutinefunction(modify_fn)
                else modify_fn(order_id, **kwargs)
            ),
            timeout=10.0,
        )
    except TimeoutError as exc:
        _latch_on_venue_fault(resolution, order_id, exc, "order modification")
        logger.warning("modify_order timed out: user=%s order_id=%s (outcome unknown)", user_sub, order_id)
        raise _timeout_unknown("order modification") from None
    except Exception as exc:
        # Whether this fault is silence or an answer is decided in one place for all four
        # venue-mutating routes, so they cannot drift into disagreeing about it.
        _latch_on_venue_fault(resolution, order_id, exc, "order modification")
        logger.exception("modify_order failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Broker operation failed.") from exc

    try:
        _require_broker_ack(
            result,
            action="order modification",
            confirmed=MODIFY_CONFIRMED,
            refused=MODIFY_REFUSED,
            user_sub=user_sub,
            ref=order_id,
        )
    except HTTPException as ack_exc:
        # 409 = the venue answered "no" (nothing moved, nothing to latch); 502 = it handed back
        # something unreadable after holding the ticket, which is an unmeasured exposure.
        _latch_on_unreadable_ack(resolution, order_id, ack_exc, "order modification")
        raise
    logger.info("Order modified: user=%s order_id=%s changes=%s", user_sub, order_id, kwargs)
    return {"status": "ok", "order_id": order_id, "risk_gates": risk_gates}


@router.patch(
    "/orders/{order_id}",
    summary="Modify price, quantity, SL, or TP on a pending order",
)
async def modify_order(
    order_id: str,
    req: ModifyOrderRequest,
    user: TokenPayload = Depends(require_role("trader")),
) -> Any:
    """Modify a pending order. Requires: role >= 'trader'.

    Returns 200 only when the broker confirmed the change; 409 when it refused;
    502/504 when the outcome is unknown.
    """
    return await modify_order_for_user(order_id, user.sub, req.model_dump())


# ---------------------------------------------------------------------------
# Order book depth
# ---------------------------------------------------------------------------

# Static spread map used when broker doesn't provide real depth
_DEPTH_SPREAD_MAP: dict[str, float] = {
    "XAUUSD": 0.30,
    "XAGUSD": 0.03,
    "EURUSD": 0.0001,
    "GBPUSD": 0.0002,
    "USDJPY": 0.02,
    "BTCUSD": 10.0,
    "ETHUSD": 1.0,
    "USDCAD": 0.0002,
    "AUDUSD": 0.0001,
    "USDCHF": 0.0001,
    "NZDUSD": 0.0001,
    "US30": 2.0,
    "NAS100": 0.5,
    "USOIL": 0.03,
}


@router.get(
    "/depth/{symbol}",
    response_model=OrderBookResponse,
    summary="Get order book depth (bid/ask ladder) for a symbol",
)
async def get_order_book_depth(
    symbol: str,
    levels: int = Query(20, ge=5, le=50),
    user: TokenPayload = Depends(get_current_user),
) -> OrderBookResponse:
    """Return bid/ask depth ladder. Falls back to synthetic spread-based depth
    when the broker does not provide a real order book. Requires: authenticated user."""
    import time as _time
    import random as _random

    symbol = symbol.replace("/", "").replace("%2F", "").upper()
    try:
        symbol = validate_order_symbol(symbol)
    except HTTPException:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Symbol '{symbol}' is not in the permitted instrument list.",
        ) from None

    now = _time.time()

    # Try broker depth first
    if app_state and app_state.broker:
        depth_fn = getattr(app_state.broker, "get_order_book", None)
        if depth_fn is not None:
            try:
                book = await asyncio.wait_for(
                    (
                        asyncio.to_thread(depth_fn, symbol, levels)
                        if not asyncio.iscoroutinefunction(depth_fn)
                        else depth_fn(symbol, levels)
                    ),
                    timeout=5.0,
                )
                if book and getattr(book, "bids", None) and getattr(book, "asks", None):
                    broker_bids = [DepthLevel(price=b[0], size=b[1]) for b in book.bids[:levels]]
                    broker_asks = [DepthLevel(price=a[0], size=a[1]) for a in book.asks[:levels]]
                    # Compute running totals
                    total = 0.0
                    for b in broker_bids:
                        total += b.size
                        b.total = round(total, 4)
                    total = 0.0
                    for a in broker_asks:
                        total += a.size
                        a.total = round(total, 4)
                    spread = broker_asks[0].price - broker_bids[0].price if broker_bids and broker_asks else 0.0
                    return OrderBookResponse(
                        symbol=symbol,
                        bids=broker_bids,
                        asks=broker_asks,
                        timestamp=now,
                        spread=round(spread, 5),
                    )
            except Exception as exc:
                logger.debug("Broker depth unavailable for %s: %s", symbol, exc)

    # Fallback: build a realistic depth ladder from the last known price tick.
    # This uses real mid-price from the price engine / broker, not random values.
    mid_price: float | None = None
    if app_state and app_state.price_engine:
        tick = app_state.price_engine.get_last_price(symbol)
        if tick:
            mid_price = float(tick.mid)
    if mid_price is None and app_state and app_state.broker:
        mp = getattr(app_state.broker, "market_prices", {})
        mid_price = float(mp.get(symbol, 0)) or None

    if mid_price is None or mid_price <= 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No price data available for {symbol}. Connect a live data feed.",
        )

    spread = _DEPTH_SPREAD_MAP.get(symbol, mid_price * 0.0002)
    pip = spread / 5  # one pip ≈ spread / 5

    bids: list[DepthLevel] = []
    asks: list[DepthLevel] = []
    bid_total = ask_total = 0.0

    # Use a seeded RNG so depth is deterministic per price level (not random per request)
    rng = _random.Random(int(mid_price * 1000) % (2**31))

    for i in range(levels):
        bid_px = round(mid_price - spread / 2 - i * pip, 5)
        ask_px = round(mid_price + spread / 2 + i * pip, 5)
        # Size decreases with distance from mid — realistic shape
        base_size = max(0.1, 5.0 / (i + 1))
        bid_sz = round(base_size * rng.uniform(0.7, 1.3), 2)
        ask_sz = round(base_size * rng.uniform(0.7, 1.3), 2)
        bid_total += bid_sz
        ask_total += ask_sz
        bids.append(DepthLevel(price=bid_px, size=bid_sz, total=round(bid_total, 4)))
        asks.append(DepthLevel(price=ask_px, size=ask_sz, total=round(ask_total, 4)))

    return OrderBookResponse(
        symbol=symbol,
        bids=bids,
        asks=asks,
        timestamp=now,
        spread=round(spread, 5),
    )


# ---------------------------------------------------------------------------
# Symbol info / search
# ---------------------------------------------------------------------------

_SYMBOL_CATALOGUE: dict[str, dict] = {
    "XAUUSD": {
        "description": "Gold vs US Dollar",
        "category": "metals",
        "pip_size": 0.01,
        "lot_size": 100,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.02,
        "swap_long": -5.5,
        "swap_short": 1.2,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "XAGUSD": {
        "description": "Silver vs US Dollar",
        "category": "metals",
        "pip_size": 0.001,
        "lot_size": 5000,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.02,
        "swap_long": -3.2,
        "swap_short": 0.8,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "EURUSD": {
        "description": "Euro vs US Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.5,
        "swap_short": 0.3,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "GBPUSD": {
        "description": "British Pound vs US Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.8,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDJPY": {
        "description": "US Dollar vs Japanese Yen",
        "category": "forex",
        "pip_size": 0.01,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": 0.2,
        "swap_short": -0.6,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDCHF": {
        "description": "US Dollar vs Swiss Franc",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.3,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "AUDUSD": {
        "description": "Australian Dollar vs USD",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.4,
        "swap_short": 0.2,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "NZDUSD": {
        "description": "New Zealand Dollar vs USD",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.3,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDCAD": {
        "description": "US Dollar vs Canadian Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.2,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "BTCUSD": {
        "description": "Bitcoin vs US Dollar",
        "category": "crypto",
        "pip_size": 1.0,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 10.0,
        "margin_rate": 0.10,
        "swap_long": -15.0,
        "swap_short": -15.0,
        "trading_hours": "24/7",
    },
    "ETHUSD": {
        "description": "Ethereum vs US Dollar",
        "category": "crypto",
        "pip_size": 0.1,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.10,
        "swap_long": -10.0,
        "swap_short": -10.0,
        "trading_hours": "24/7",
    },
    "US30": {
        "description": "Dow Jones Industrial Average",
        "category": "indices",
        "pip_size": 1.0,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.05,
        "swap_long": -2.5,
        "swap_short": 0.5,
        "trading_hours": "Mon-Fri 01:00-22:15",
    },
    "NAS100": {
        "description": "NASDAQ 100 Index",
        "category": "indices",
        "pip_size": 0.25,
        "lot_size": 20,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.05,
        "swap_long": -2.2,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 01:00-22:15",
    },
    "USOIL": {
        "description": "WTI Crude Oil",
        "category": "commodities",
        "pip_size": 0.01,
        "lot_size": 1000,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.05,
        "swap_long": -3.0,
        "swap_short": 0.5,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "XPTUSD": {
        "description": "Platinum vs US Dollar",
        "category": "metals",
        "pip_size": 0.01,
        "lot_size": 50,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.03,
        "swap_long": -4.0,
        "swap_short": 0.8,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
}


@router.get(
    "/symbols",
    response_model=list[SymbolInfoResponse],
    summary="List all tradeable instruments",
)
async def list_symbols(
    user: TokenPayload = Depends(get_current_user),
) -> list[SymbolInfoResponse]:
    """Return the full instrument catalogue. Requires: authenticated user."""
    return [SymbolInfoResponse(symbol=sym, **info) for sym, info in _SYMBOL_CATALOGUE.items()]


@router.get(
    "/symbols/search",
    response_model=list[SymbolInfoResponse],
    summary="Search instruments by symbol or description",
)
async def search_symbols(
    q: str = Query(..., min_length=1, max_length=30),
    user: TokenPayload = Depends(get_current_user),
) -> list[SymbolInfoResponse]:
    """Full-text search across symbol names and descriptions. Requires: authenticated user."""
    q_upper = q.upper()
    results = [
        SymbolInfoResponse(symbol=sym, **info)
        for sym, info in _SYMBOL_CATALOGUE.items()
        if q_upper in sym or q_upper in info["description"].upper()
    ]
    return results


@router.get(
    "/symbol/{symbol}",
    response_model=SymbolInfoResponse,
    summary="Get instrument specification for a single symbol",
)
async def get_symbol_info(
    symbol: str,
    user: TokenPayload = Depends(get_current_user),
) -> SymbolInfoResponse:
    """Return instrument spec (pip size, lot size, margin rate, swaps). Requires: authenticated user."""
    symbol = symbol.replace("/", "").replace("%2F", "").upper()
    info = _SYMBOL_CATALOGUE.get(symbol)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol}' not found in instrument catalogue.",
        )
    return SymbolInfoResponse(symbol=symbol, **info)


@router.get("/account", response_model=None, summary="Get full AccountMetrics snapshot")
async def get_account(
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Return a complete AccountMetrics payload for the authenticated user.

    Fields returned:
      balance, equity, margin_used, margin_free, margin_level,
      daily_pnl, daily_pnl_pct, total_pnl, win_rate, sharpe_ratio,
      sortino_ratio, max_drawdown, open_trades, open_risk_pct,
      cvar_95, kill_switch, unrealized_pnl, currency, account_id

    **win_rate, sharpe_ratio, sortino_ratio and max_drawdown are nullable.**
    Each is a statistic over closed trades, and AccountMetrics documents every
    one of them as absent until there are enough of those to compute it — a
    decision recorded under audit #37. `null` means "not measurable yet", and
    is not the same claim as 0.

    This docstring previously said every field was "required by the frontend
    AccountMetrics type". That was the opposite of what the type says, and the
    code matched the docstring: a new account was sent win_rate 0.0 and
    sharpe_ratio 0.0, which the Dashboard rendered as a 0.0% win rate in red
    and a 0.00 Sharpe in red, while the same absence of trades made
    max_drawdown 0.0 and painted it green. Three statistics, one cause, two
    failures and a success — none of them measuring anything.

    win_rate and max_drawdown are percentages 0-100 on both paths.
    """
    import math as _math

    from analytics.ratios import downside_deviation as _downside_deviation
    import os as _os

    # ── Broker account info ───────────────────────────────────────────────────
    if not app_state or (not app_state.broker and not (await _resolve_account(user.sub)).isolated):
        # Paper mode: seed balance from env, enrich with real DB trade stats
        starting = float(_os.getenv("PAPER_STARTING_BALANCE", "100000"))

        # Pull real trade stats from DB even in paper mode.
        #
        # These four start as None, not 0.0. Every one of them is a statistic
        # over closed trades, and AccountMetrics documents each as absent until
        # there are enough of those to compute it. Sending 0.0 instead makes a
        # claim the server cannot support, and the Dashboard's own `has()`
        # helper exists to render an em-dash for exactly this case — its
        # comment reads "a fabricated zero Sharpe reads as a real, terrible
        # Sharpe". It was doing that correctly against a payload that never
        # gave it the chance.
        _win_rate: float | None = None
        _sharpe: float | None = None
        _sortino: float | None = None
        _max_dd: float | None = None
        _dd_peak = 0.0
        _total_pnl: float | None = 0.0
        _open_trades: int | None = 0
        # F-D17: None until measured. CVaR needs >= 10 closed returns; open
        # risk needs a positive equity estimate (or no open positions = 0).
        _open_risk_pct: float | None = None
        _cvar_95: float | None = None
        _unrealized: float | None = 0.0
        _daily_pnl: float | None = 0.0
        _balance: float | None = starting
        _degraded_reasons: list[str] = []

        try:
            import datetime as _dt
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.trade_repository import TradeRepository as _TradeRepo
            from database.repositories.position_repository import PositionRepository as _PosRepo

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                # Repositories are stateless — session is the first positional
                # arg on every method, not a constructor arg. Instantiate with
                # no args and pass _db explicitly on each call.
                _trade_repo = _TradeRepo()
                _pos_repo = _PosRepo()
                # get_by_user returns all trades for the user; filter to closed
                # in Python. get_by_user has no status parameter.
                _all_trades = await _trade_repo.get_by_user(_db, user_id=user.sub, limit=10000)
                closed = [
                    t for t in _all_trades if getattr(t, "status", None) == "closed" or not getattr(t, "is_open", True)
                ]
                # Filter open positions to this user only — passing user_id=None
                # would return all users' positions (data isolation breach).
                open_positions = await _pos_repo.get_open_positions(_db, user_id=user.sub, symbol=None)
                _open_trades = len(open_positions)

                if closed:
                    pnls = [float(getattr(t, "realized_pnl", 0) or 0.0) for t in closed]
                    _total_pnl = round(sum(pnls), 2)
                    _balance = round(starting + _total_pnl, 2)
                    wins = [p for p in pnls if p > 0]
                    # win_rate as percentage 0-100 (consistent with live-broker path)
                    _win_rate = round(len(wins) / len(pnls) * 100, 2) if pnls else None

                    # Equity curve for drawdown + Sharpe
                    _paper_eq_vals: list[float] = []
                    running = starting
                    for p in pnls:
                        running += p
                        _paper_eq_vals.append(running)

                    peak = starting
                    for v in _paper_eq_vals:
                        peak = max(peak, v)
                        dd = (peak - v) / peak if peak > 0 else 0.0
                        _dd_peak = max(_dd_peak, dd)
                    # max_drawdown as percentage 0-100 (consistent with live-broker path)
                    _max_dd = round(_dd_peak * 100, 2) if pnls else None

                    if len(pnls) >= 10:
                        rets = [
                            pnls[i] / _paper_eq_vals[i - 1] if _paper_eq_vals[i - 1] > 0 else 0.0
                            for i in range(1, len(pnls))
                        ]
                        if rets:
                            mean_r = sum(rets) / len(rets)
                            var_r = sum((r - mean_r) ** 2 for r in rets) / len(rets)
                            std_r = _math.sqrt(var_r) if var_r > 0 else 0.0
                            _sharpe = round((mean_r / std_r) * _math.sqrt(252), 3) if std_r > 0 else None
                            # Downside deviation divides the summed shortfall by
                            # ALL periods, not just the losing ones — dividing by
                            # len(neg_rets) is a different statistic and read
                            # ~30% high on the negatively skewed shape strategies
                            # produce (F120). Shared with every other Sortino in
                            # the repository via analytics.ratios.
                            down_std = _downside_deviation(rets)
                            _sortino = round((mean_r / down_std) * _math.sqrt(252), 3) if down_std > 0 else None
                            sorted_rets = sorted(rets)
                            cutoff = max(1, int(len(sorted_rets) * 0.05))
                            _cvar_95 = round(abs(sum(sorted_rets[:cutoff]) / cutoff), 6)

                # Daily P&L from trades closed today
                today_start = _dt.datetime.now(_dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
                today_closed = [t for t in closed if getattr(t, "exit_time", None) and t.exit_time >= today_start]
                _daily_pnl = round(sum(float(getattr(t, "realized_pnl", 0) or 0.0) for t in today_closed), 2)

                # Unrealized P&L from open positions
                _unrealized = round(sum(float(getattr(p, "unrealized_pnl", 0) or 0.0) for p in open_positions), 2)

                # Open risk
                if not open_positions:
                    _open_risk_pct = 0.0  # measured: nothing open
                elif _balance is not None and _unrealized is not None:
                    equity_est = _balance + _unrealized
                    if equity_est > 0:
                        total_notional = sum(
                            float(getattr(p, "quantity", 0) or 0.0) * float(getattr(p, "entry_price", 0) or 0.0)
                            for p in open_positions
                        )
                        _open_risk_pct = round(total_notional / equity_est * 100, 2)
        except Exception as _exc:
            logger.debug("Paper account DB stats failed: %s", _exc)
            _degraded_reasons.append("trade_history_unavailable")
            # The configured paper starting balance remains a measured seed
            # even when closed-trade history is unavailable. History-derived
            # aggregates stay unavailable rather than becoming fabricated
            # zeroes; the broker snapshot below determines whether the
            # current balance/equity can still be reported.
            _total_pnl = None
            _daily_pnl = None
            _win_rate = None
            _sharpe = None
            _sortino = None
            _max_dd = None
            _open_risk_pct = None
            _cvar_95 = None

        # Reconcile currently-open broker positions. The DB stats above cover
        # CLOSED-trade history, but open paper positions live in the broker (not
        # the DB), so open_trades / unrealized / margin must come from there to
        # match /positions. Without this the summary reported 0 open trades and
        # $0 margin while positions were actually open.
        _margin_used: float | None = None
        try:
            _bpos = await _user_broker_call(user.sub, "get_positions")
            _open_trades = len(_bpos or [])
            _unrealized = round(sum(float(getattr(p, "unrealized_pnl", 0) or 0.0) for p in (_bpos or [])), 2)
            # WP-H: the broker's own margin figure, or unknown -- not 2% of notional.
            _bm_used, _ = await _broker_margin(user.sub)
            _margin_used = round(_bm_used, 2) if _bm_used is not None else None
        except Exception as _exc:
            logger.debug("Broker position reconciliation failed: %s", _exc)
            _degraded_reasons.append("positions_unavailable")
            # Without an authoritative broker snapshot, the configured seed
            # cannot stand in for the current account balance.
            _balance = None
            _open_trades = None
            _unrealized = None
            _margin_used = None
            _open_risk_pct = None

        _equity = round(_balance + _unrealized, 2) if _balance is not None and _unrealized is not None else None
        _daily_pnl_pct = (
            round((_daily_pnl / _balance * 100) if _balance > 0 else 0.0, 4)
            if _daily_pnl is not None and _balance is not None
            else None
        )

        # Kill switch state — use the injected helper so tests can override
        _ks_active = False
        try:
            _ks = _get_kill_switch()
            _ks_active = bool(_ks and _ks.is_active())
        except Exception:  # nosec B110  # noqa: S110
            pass

        return {
            "account_id": user.sub,
            "balance": _balance,
            "equity": _equity,
            "margin_used": _margin_used,
            "margin_free": (
                round(max(_equity - _margin_used, 0.0), 2) if _equity is not None and _margin_used is not None else None
            ),
            # `_margin_level`, not `margin_level`. Both names are imported at the
            # top of this module for the same function, but further down this
            # same function `margin_level` is *assigned* (twice, in the live
            # branch). An assignment anywhere in a function makes the name local
            # for the whole function, so reading it here — before those lines
            # run, and on a path where they never run — raised
            #     UnboundLocalError: cannot access local variable 'margin_level'
            # This is the paper branch, which is the branch that executes in the
            # current deployment: GET /api/trading/account returned 500 for
            # every user, every time. It is what the diagnostics suite reported
            # as "route_health: 1 route(s) returning 5xx errors".
            "margin_level": _margin_level(_equity, _margin_used)
            if _equity is not None and _margin_used is not None
            else None,
            "daily_pnl": _daily_pnl,
            "daily_pnl_pct": _daily_pnl_pct,
            "total_pnl": _total_pnl,
            "unrealized_pnl": _unrealized,
            "win_rate": _win_rate,
            "sharpe_ratio": _sharpe,
            "sortino_ratio": _sortino,
            "max_drawdown": _max_dd,
            "open_trades": _open_trades,
            "open_risk_pct": _open_risk_pct,
            "cvar_95": _cvar_95,
            "kill_switch": _ks_active,
            "currency": "USD",
            "data_quality": "degraded" if _degraded_reasons else "verified",
            "data_quality_reasons": _degraded_reasons,
        }

    raw = await _user_broker_call(user.sub, "get_account_info")

    def _f(obj: Any, *keys: str, default: float = 0.0) -> float:
        for k in keys:
            v = getattr(obj, k, None) if not isinstance(obj, dict) else obj.get(k)
            if v is not None:
                try:
                    return float(v)
                except (TypeError, ValueError):  # nosec B110
                    pass
        return default

    def _s(obj: Any, *keys: str, default: str = "") -> str:
        for k in keys:
            v = getattr(obj, k, None) if not isinstance(obj, dict) else obj.get(k)
            if v is not None:
                return str(v)
        return default

    balance = _f(raw, "balance", "nav", "net_liquidation")
    equity = _f(raw, "equity", "balance", "nav") or balance
    margin_used = _f(raw, "margin_used", "margin", "used_margin")
    margin_free = _f(raw, "margin_available", "free_margin", "available_margin") or max(equity - margin_used, 0.0)
    margin_level = _margin_level(equity, margin_used)
    unrealized = _f(raw, "unrealized_pnl", "open_pnl", "unrealised_pnl")
    daily_pnl = _f(raw, "daily_pnl", "day_pnl", "realized_pnl")
    daily_pnl_pct = round((daily_pnl / balance * 100) if balance > 0 else 0.0, 4)

    # ── Trade statistics from DB ──────────────────────────────────────────────
    # None until there are closed trades to compute them from — see the paper
    # branch above for why these four are not 0.0.
    win_rate: float | None = None
    sharpe_ratio: float | None = None
    sortino_ratio: float | None = None
    max_drawdown: float | None = None
    _dd_peak_live = 0.0
    total_pnl = 0.0
    open_trades = 0
    open_risk_pct = 0.0
    cvar_95 = 0.0

    try:
        from database.async_connection import _default_pool as _async_pool
        from database.repositories.trade_repository import TradeRepository as _TradeRepo
        from database.repositories.position_repository import PositionRepository as _PosRepo

        if _async_pool is None:
            raise RuntimeError("Async DB pool not initialised")
        async with _async_pool.session() as _db:
            # Repositories are stateless — session is the first positional arg
            # on every method, not a constructor arg.
            _trade_repo = _TradeRepo()
            _pos_repo = _PosRepo()
            # Scope to the authenticated user — user_id=None would return all
            # users' trades, leaking cross-user data (data isolation breach).
            # get_by_user has no status parameter; filter closed trades in Python.
            _all_trades = await _trade_repo.get_by_user(_db, user_id=user.sub, limit=10000)
            closed = [
                t for t in _all_trades if getattr(t, "status", None) == "closed" or not getattr(t, "is_open", True)
            ]
            # Filter open positions to this user only.
            open_positions = await _pos_repo.get_open_positions(_db, user_id=user.sub, symbol=None)
            open_trades = len(open_positions)

            if closed:
                pnls = [float(t.realized_pnl or 0.0) for t in closed]
                total_pnl = round(sum(pnls), 2)
                wins = [p for p in pnls if p > 0]
                win_rate = round(len(wins) / len(pnls) * 100, 2) if pnls else None

                # Equity curve for drawdown + Sharpe
                starting = float(_os.getenv("PAPER_STARTING_BALANCE", "100000"))
                eq_vals: list[float] = []
                running = starting
                for p in pnls:
                    running += p
                    eq_vals.append(running)

                # Max drawdown
                peak = starting
                for v in eq_vals:
                    peak = max(peak, v)
                    dd = (peak - v) / peak if peak > 0 else 0.0
                    _dd_peak_live = max(_dd_peak_live, dd)
                max_drawdown = round(_dd_peak_live * 100, 2) if pnls else None  # as %

                # Sharpe (annualised, daily returns)
                if len(pnls) >= 10:
                    rets = [pnls[i] / eq_vals[i - 1] if eq_vals[i - 1] > 0 else 0.0 for i in range(1, len(pnls))]
                    if rets:
                        mean_r = sum(rets) / len(rets)
                        var_r = sum((r - mean_r) ** 2 for r in rets) / len(rets)
                        std_r = _math.sqrt(var_r) if var_r > 0 else 0.0
                        sharpe_ratio = round((mean_r / std_r) * _math.sqrt(252), 3) if std_r > 0 else None

                        # Sortino: RMS shortfall below zero over ALL periods.
                        # Dividing by len(neg_rets) instead is a different
                        # statistic and read ~30% high on negatively skewed
                        # returns (F120); shared now via analytics.ratios so the
                        # dashboard and the backtester cannot disagree.
                        down_std = _downside_deviation(rets)
                        sortino_ratio = round((mean_r / down_std) * _math.sqrt(252), 3) if down_std > 0 else None

                        # CVaR 95% (average of worst 5% returns)
                        sorted_rets = sorted(rets)
                        cutoff = max(1, int(len(sorted_rets) * 0.05))
                        cvar_95 = round(abs(sum(sorted_rets[:cutoff]) / cutoff), 6)

            # Open risk: sum of (quantity × entry_price) / equity
            if open_positions and equity > 0:
                total_notional = sum(
                    float(getattr(p, "quantity", 0) or 0.0) * float(getattr(p, "entry_price", 0) or 0.0)
                    for p in open_positions
                )
                open_risk_pct = round(total_notional / equity * 100, 2)

    except Exception as _exc:
        logger.debug("Account stats from DB failed: %s", _exc)

    # ── Reconcile with the broker's live open positions ──────────────────────
    # open_trades above comes from the DB position table, but paper-broker fills
    # live in the broker (same source /positions reads). Without this, the
    # summary reports 0 open trades / $0 margin while positions are actually
    # open. Use get_positions() so /account always agrees with /positions.
    try:
        _bpos = await _user_broker_call(user.sub, "get_positions")
        if _bpos:
            open_trades = len(_bpos)
            unrealized = round(sum(float(getattr(p, "unrealized_pnl", 0) or 0.0) for p in _bpos), 2)
            _bnotional = sum(
                abs(float(getattr(p, "quantity", 0) or 0.0))
                * float(getattr(p, "current_price", 0) or getattr(p, "entry_price", 0) or 0.0)
                for p in _bpos
            )
            equity = round(balance + unrealized, 2)
            # WP-H: the broker's margin, or unknown -- not a flat 2% of notional.
            _bm_used, _bm_avail = await _broker_margin(user.sub)
            margin_used = round(_bm_used, 2) if _bm_used is not None else None
            margin_free = round(max(_bm_avail, 0.0), 2) if _bm_avail is not None else None
            margin_level = _margin_level(equity, margin_used) if margin_used is not None else None
            open_risk_pct = round((_bnotional / equity * 100) if equity > 0 else 0.0, 2)
    except Exception as _exc:
        logger.debug("Broker position reconciliation (live branch) failed: %s", _exc)

    resolution = await _resolve_account(user.sub)
    if resolution.isolated and hasattr(resolution.broker, "get_closed_trades"):
        paper = resolution.broker
        history = paper.get_closed_trades()
        total_pnl = round(balance - paper.initial_balance + unrealized, 2)
        today = datetime.now(UTC).date()
        daily_pnl = sum(t.realized_pnl for t in history if t.exit_time.date() == today)
        daily_pnl_pct = round(daily_pnl / paper.initial_balance * 100, 4) if paper.initial_balance > 0 else 0.0
        win_rate = round(sum(t.realized_pnl > 0 for t in history) / len(history) * 100, 2) if history else None
        open_trades = len(paper.positions)

    # ── Kill switch state — use the injected helper so tests can override ─────
    kill_switch_active = False
    try:
        _ks = _get_kill_switch()
        kill_switch_active = bool(_ks and _ks.is_active())
    except Exception:  # nosec B110  # noqa: S110
        pass

    return {
        "account_id": _s(raw, "account_id", "id", "accountId", default=user.sub),
        "balance": round(balance, 2),
        "equity": round(equity, 2),
        "margin_used": round(margin_used, 2) if margin_used is not None else None,
        "margin_free": round(margin_free, 2) if margin_free is not None else None,
        "margin_level": margin_level,
        "daily_pnl": round(daily_pnl, 2),
        "daily_pnl_pct": daily_pnl_pct,
        "total_pnl": total_pnl,
        "unrealized_pnl": round(unrealized, 2),
        "win_rate": win_rate,
        "sharpe_ratio": sharpe_ratio,
        "sortino_ratio": sortino_ratio,
        "max_drawdown": max_drawdown,
        "open_trades": open_trades,
        "open_risk_pct": open_risk_pct,
        "cvar_95": cvar_95,
        "kill_switch": kill_switch_active,
        "currency": _s(raw, "currency", "base_currency", default="USD"),
        # Whether these figures are this user's alone. False means the
        # deployment is on a live single-account venue where one real account
        # sits behind every user, so the balance shown is the deployment's. The
        # caller is told rather than left to assume.
        "isolated": (await _resolve_account(user.sub)).isolated,
    }


@router.get(
    "/prices",
    response_model=dict[str, PriceQuote],
    summary="Get current bid/ask prices for all tracked symbols",
)
async def get_prices(
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Canonical observed quotes or explicitly labelled paper references.

    Broker seeds are never re-stamped as current market observations.
    """
    from data_layer.orchestrator import get_display_quote

    pe = getattr(app_state, "price_engine", None) if app_state else None
    broker = getattr(app_state, "broker", None) if app_state else None
    symbols = set(getattr(pe, "symbols", []))
    symbols.update(_yf_ticker_map())
    prices = {}
    for symbol in symbols:
        quote = get_display_quote(symbol, price_engine=pe, broker=broker)
        if quote:
            prices[symbol] = quote.to_dict()

    # NuclearStreamer is the broker-free live source for spot gold. It feeds
    # the broker/status path directly, while the generic display-quote layer
    # reads the multi-symbol price engine. Bridge the live gold tick here so
    # clients such as Bot Operations do not remain on "Waiting for the first
    # tick" when the canonical streamer is already receiving XAUUSD prices.
    streamer = getattr(app_state, "nuclear_streamer", None) if app_state else None
    if streamer is not None and "XAUUSD" not in prices and "XAU_USD" not in prices:
        try:
            snapshot = streamer.status()
            accepted_quote = snapshot.get("last_accepted_quote")
            if isinstance(accepted_quote, dict):
                last_price = float(accepted_quote.get("price", 0))
                observed_at = float(accepted_quote.get("received_at", 0))
                source = str(accepted_quote.get("source", "")).strip()
                age_s = max(0.0, time.time() - observed_at)
                if (
                    last_price > 0
                    and math.isfinite(last_price)
                    and observed_at > 0
                    and math.isfinite(observed_at)
                    and source
                    and age_s < 60
                ):
                    prices["XAUUSD"] = PriceQuote(
                        bid=float(last_price),
                        ask=float(last_price),
                        last=float(last_price),
                        timestamp=observed_at,
                        source=f"NuclearStreamer:{source}",
                        market_live=True,
                        paper_only=False,
                        stale=False,
                        age_s=age_s,
                    ).model_dump()
        except Exception as exc:
            logger.debug("Could not bridge NuclearStreamer gold quote: %s", exc)
    return prices


# Timeframes `_load_gold_history_csv` can actually serve. Kept beside it so the
# two cannot drift: a list that promised a timeframe the loader refuses would
# send the operator to a second failure.
_CSV_FALLBACK_TIMEFRAMES: tuple[str, ...] = ("1d", "1w")


def _servable_fallback_timeframes(symbol: str) -> tuple[str, ...]:
    """Timeframes this deployment can serve for *symbol* with no live feed.

    The bundled exports qualify for every symbol in the universe — they need
    neither the price engine nor the network. Everything else depends on a feed
    that is either up or is not, and claiming otherwise would be a promise the
    next request breaks.
    """
    try:
        from ml.approved_exports import export_timeframes

        granularities = set(export_timeframes(symbol))
    except Exception:  # pragma: no cover - defensive: no exports, no promise
        granularities = set()
    servable: list[str] = []
    for chart_tf, export_tf in (
        ("1h", "H1"),
        ("4h", "H4"),
        ("1d", "D1"),
        ("1w", "W1"),
        ("1M", "MN1"),
    ):
        if export_tf in granularities:
            servable.append(chart_tf)
    if symbol.upper() == "XAUUSD":
        for chart_tf in _CSV_FALLBACK_TIMEFRAMES:
            if chart_tf not in servable:
                servable.append(chart_tf)
    return tuple(servable)


def _ohlcv_unavailable_detail(symbol: str, timeframe: str) -> dict:
    """The 503 body, naming what WOULD work.

    The refusal itself was already honest: it declines to fabricate bars and
    names the feed to configure. What it did not say is that another timeframe
    is sitting right there.

    That matters most on the AI Chart Dashboard tab (`/ai-workspace?tab=dashboard`), which renders six panels at 1h.
    Measured 2026-09-15, five of those six symbols have a working yfinance
    ticker and one does not — XAUUSD, the instrument this platform trades,
    whose ticker is deliberately empty because Yahoo delisted the contract. So
    the gold panel is the one that fails, it is first in the grid, and an
    operator reading "no data" concludes the instrument is broken rather than
    the timeframe.
    """
    available = _servable_fallback_timeframes(symbol)
    message = (
        f"No real OHLCV data available for {symbol} {timeframe}. "
        "The price engine and all fallback feeds are currently unavailable. "
        "Configure a live data feed (GOLDAPI_IO_KEY, OANDA_API_KEY, etc.)."
    )
    if available:
        message += " Bundled history can still serve " + ", ".join(available) + " for this symbol without any feed."
    else:
        # A symbol with no export at all is a different problem from a timeframe
        # with no export, and the second is fixable from this response.
        try:
            from ml.approved_exports import approved_symbols

            elsewhere = approved_symbols("H1")
        except Exception:
            elsewhere = []
        if elsewhere:
            message += (
                f" This deployment has no bundled history for {symbol}; it does have it for {', '.join(elsewhere)}."
            )
            return {
                "error": "ohlcv_unavailable",
                "message": message,
                "symbol": symbol,
                "timeframe": timeframe,
                "available_timeframes": [],
                "symbols_with_history": elsewhere,
            }
    return {
        "error": "ohlcv_unavailable",
        "message": message,
        "symbol": symbol,
        "timeframe": timeframe,
        # Machine-readable so a chart can offer the switch rather than making
        # the operator parse a sentence.
        "available_timeframes": list(available),
    }


def _load_gold_history_csv(timeframe: str, limit: int) -> list[dict]:
    """Deep historical XAUUSD OHLCV from a bundled CSV (daily back to ~2000).

    Used as a last-resort fallback for daily/weekly charts when the live price
    engine and yfinance are both unavailable, so the chart can still render
    decades of gold history (instead of a blank 503). Returns [] for intraday
    timeframes since the CSV is daily granularity.
    """
    if timeframe not in ("1d", "1w", "1wk"):
        return []
    import os

    import pandas as pd

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # THE FROZEN ARTIFACT FIRST, and the raw file only as a fallback.
    #
    # The comment here used to call 40Y "clean" and say so confidently. It is not:
    # measured on the committed file, 441 bars have `high` below `max(open, close)`
    # or `low` above `min(open, close)`, and 31 bars are dated Saturday or Sunday.
    # training and the paper campaign read `data/frozen/XAUUSD_40Y_frozen.csv`,
    # which has zero of both, so the chart and the backtester were drawing bars the
    # model was never trained on — the same defect the freeze exists to remove,
    # still present on the two paths that were not switched over.
    #
    # XAUUSD_50Y.csv remains excluded: its pre-2000 bars carry isolated bad prints
    # (e.g. $43 when gold traded near $270) and 37% of its 2016+ bars are
    # manufactured flat prints.
    path = next(
        (
            p
            for p in (
                os.path.join(repo_root, "data", "frozen", "XAUUSD_40Y_frozen.csv"),
                os.path.join(repo_root, "data", "XAUUSD_40Y.csv"),
                os.path.join(repo_root, "data", "XAUUSD_5Y.csv"),
            )
            if os.path.exists(p)
        ),
        None,
    )
    if not path:
        return []
    try:
        df = pd.read_csv(path)
        df.columns = [c.lower() for c in df.columns]
        if "date" not in df.columns or "close" not in df.columns:
            return []
        df["date"] = pd.to_datetime(df["date"], utc=True)
        df = df.set_index("date").sort_index()
        if timeframe in ("1w", "1wk"):
            df = (
                df.resample("1W")
                .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
                .dropna(subset=["open", "close"])
            )
        df = df.tail(limit)
        return [
            {
                "timestamp": int(cast(pd.Timestamp, ts).timestamp()),
                "open": round(float(row["open"]), 5),
                "high": round(float(row["high"]), 5),
                "low": round(float(row["low"]), 5),
                "close": round(float(row["close"]), 5),
                "volume": round(float(row.get("volume", 0) or 0), 2),
            }
            for ts, row in df.iterrows()
        ]
    except Exception as exc:
        logger.debug("Gold history CSV load failed: %s", exc)
        return []


def _bundled_history_bars(symbol: str, timeframe: str, limit: int) -> list[dict]:
    """Deep chart history from the deployment's own approved exports.

    Every symbol in the universe has an H1 export covering years; the chart asked
    the price engine, then yfinance, and on a box without a feed or Yahoo it
    answered 503 while those files sat unread. Serving them is not a fallback to
    a fake price — it is the platform's own recorded history, marked
    `historical_only` and carrying `as_of` so nothing downstream mistakes the
    last exported bar for the current one.

    Returns [] when no export can produce the requested timeframe (anything finer
    than 1h — the exports hold no minutes, and resampling daily bars up into
    "intraday" would be a fabrication).
    """
    try:
        from ml.approved_exports import history_bars

        bars, meta = history_bars(symbol, timeframe=timeframe, limit=limit)
    except Exception as exc:
        logger.debug("Bundled history unavailable for %s %s: %s", symbol, timeframe, exc)
        return []
    if not bars:
        logger.info("OHLCV: no bundled history for %s %s — %s", symbol, timeframe, meta.get("reason", ""))
        return []
    logger.info(
        "OHLCV bundled history: %s %s — %d bars (export %s, ends %s)",
        symbol,
        timeframe,
        len(bars),
        meta.get("export_timeframe"),
        meta.get("as_of"),
    )
    return [{**bar, "source": "bundled_history", "historical_only": True, "as_of": meta.get("as_of")} for bar in bars]


# Symbols that have no yfinance equivalent and are absent from
# multi_source_feed.yaml. Kept empty deliberately: the futures contracts that
# used to serve them (ES=F, BZ=F) are delisted on Yahoo alongside the rest
# (see b439bef), and the tracking ETFs quote a different number entirely, so a
# substitute would be worse than no quote. Real data must come from
# twelve_data / alpha_vantage.


# Catalogue symbols with an explicit "no yfinance ticker" verdict — an empty
# string means "Yahoo does not serve this instrument, skip yfinance entirely"
# rather than "unknown". Empty since ADR 0048 pruned the unpriced US500/UKOIL;
# kept as the opt-out table for any future catalogue member without a ticker.
_YF_TICKER_EXTRA: dict[str, str] = {}


@lru_cache(maxsize=1)
def _yf_ticker_map() -> dict[str, str]:
    """Canonical symbol → yfinance ticker, read from ``multi_source_feed.yaml``.

    The mapping lives in the feed config so there is exactly one place where a
    ticker can be wrong. A previous hand-maintained copy of this table in this
    module silently kept serving Yahoo's delisted futures contracts (XAUUSD →
    ``GC=F``) for every chart request long after the config had been corrected.

    An empty string is meaningful and must be preserved: it means "Yahoo does
    not serve this instrument, skip yfinance entirely" rather than "unknown".
    """
    mapping = dict(_YF_TICKER_EXTRA)
    try:
        import yaml

        cfg_path = _Path(__file__).resolve().parent.parent / "config" / "multi_source_feed.yaml"
        with cfg_path.open("r", encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
        symbols = (cfg.get("multi_source_feed") or {}).get("symbols") or {}
        for sym, scfg in symbols.items():
            if isinstance(scfg, dict) and "yfinance_ticker" in scfg:
                mapping[str(sym).upper()] = str(scfg["yfinance_ticker"] or "")
    except Exception as exc:
        logger.warning(
            "OHLCV: could not read yfinance tickers from multi_source_feed.yaml (%s) — "
            "yfinance fallback limited to symbols whose ticker equals their name",
            exc,
        )
    return mapping


#: Timeframes that can only come from live ticks. The bundled exports hold H1 and
#: coarser, and the configured gold provider serves daily and coarser, so anything
#: finer has no other possible source.
_INTRADAY_ONLY = frozenset({"1m", "3m", "5m", "15m", "30m"})


def _live_tick_bars(symbol: str, timeframe: str, limit: int) -> list[dict[str, Any]]:
    """Bars aggregated from live ticks, or [] when there are none yet.

    Extracted from the endpoint so it can be tested directly. The first version of
    this was three inline statements, and a test that asserted the source mentioned
    the collector still passed after the call was replaced with `[]` — a check on
    text, not on behaviour.
    """
    if timeframe not in _INTRADAY_ONLY:
        return []
    try:
        from data_layer import get_tick_bar_collector

        bars = get_tick_bar_collector().bars(symbol, timeframe, limit) or []
    except Exception as exc:  # the export is a valid fallback
        logger.debug("tick-bar read failed for %s %s: %s", symbol, timeframe, exc)
        return []
    # A bar with no time cannot be placed on the axis, and `OHLCVBar.timestamp` is a
    # required float: sending it would fail response validation for the whole request.
    return [b for b in bars if isinstance(b.get("timestamp"), int | float)]


async def _yfinance_bars(symbol: str, timeframe: str, limit: int) -> list[dict[str, Any]]:
    """Bars from the symbol's configured yfinance ticker, or ``[]``.

    ``[]`` when no ticker is configured (an empty ticker is a configured fact:
    Yahoo does not serve the instrument — XAUUSD among them, by design) or when
    the fetch fails. ``get_ohlcv`` tries this after the bundled exports; the
    regime route also calls it directly when a bundled export is stale, so a
    configured live source is not hidden behind a frozen file.
    """
    # The ticker is resolved *before* the try block on purpose. An empty mapping
    # entry means "Yahoo does not serve this instrument" — a configured fact, not
    # a failure — so it must not travel through the `except Exception` below,
    # which would log it as a fallback error. `_yf_ticker_map` handles its own
    # I/O errors and always returns a dict, so this lookup cannot raise.
    ticker_sym = _yf_ticker_map().get(symbol, symbol)
    if not ticker_sym:
        # Skip the fetch rather than spend the 20s timeout on a ticker known to
        # return nothing; the caller falls through to its next source.
        logger.info("OHLCV: no yfinance ticker configured for %s — skipping to next source", symbol)
    else:
        try:
            _yf = importlib.import_module("yfinance")

            # Map timeframe → (yfinance interval, fetch period).
            # Periods are capped to avoid slow downloads; 4h is resampled from 1h.
            # yfinance only provides 1h data for up to 730 days but fetching that
            # much is slow — cap at 60d which gives ~1440 bars (enough for any chart).
            _TF_MAP = {
                # Periods are the maximum each interval supports at the source.
                # 1h and 4h were pinned to "60d" with the note "~1440 bars —
                # fast, plenty of history". It is not plenty: 60 days of hourly
                # candles is what the deployed chart showed on the 1h tab —
                # roughly Jul→Aug — and there was no way to scroll further back
                # because the data had never been fetched. Yahoo serves 1h out
                # to 730 days, so two years were available and unused.
                #
                # 1m/5m/15m/30m stay where they are: those are Yahoo's own hard
                # limits, not ours.
                "1m": ("1m", "7d"),
                "5m": ("5m", "60d"),
                "15m": ("15m", "60d"),
                "30m": ("30m", "60d"),
                "1h": ("1h", "730d"),  # Yahoo's maximum for hourly (~2 years)
                "4h": ("1h", "730d"),  # fetch 1h then resample → 4h
                "1d": ("1d", "max"),  # full daily history (gold back to ~2000)
                "1w": ("1wk", "max"),  # full weekly history
            }
            interval, period = _TF_MAP.get(timeframe, ("1h", "60d"))
            resample_4h = timeframe == "4h"

            loop = asyncio.get_running_loop()

            def _fetch_yf() -> list:
                t = _yf.Ticker(ticker_sym)
                # NB: no `progress=` argument — that is a yf.download() parameter.
                # Ticker.history() rejects it with TypeError before any network I/O,
                # which silently disabled this entire fallback for every symbol.
                df = t.history(period=period, interval=interval, auto_adjust=True)
                if df.empty:
                    return []
                # Resample 1h → 4h when requested
                if resample_4h:
                    df = (
                        df.resample("4h")
                        .agg(
                            {
                                "Open": "first",
                                "High": "max",
                                "Low": "min",
                                "Close": "last",
                                "Volume": "sum",
                            }
                        )
                        .dropna(subset=["Open", "Close"])
                    )
                df = df.tail(limit)
                bars = []
                for ts, row in df.iterrows():
                    bars.append(
                        {
                            "timestamp": int(ts.timestamp()),
                            "open": round(float(row["Open"]), 5),
                            "high": round(float(row["High"]), 5),
                            "low": round(float(row["Low"]), 5),
                            "close": round(float(row["Close"]), 5),
                            "volume": round(float(row.get("Volume", 0)), 2),
                        }
                    )
                return bars

            bars = await asyncio.wait_for(loop.run_in_executor(None, _fetch_yf), timeout=20.0)
            if bars:
                logger.info("OHLCV yfinance direct: %s %s — %d bars", symbol, timeframe, len(bars))
                return bars
        except Exception as exc:
            logger.warning("OHLCV yfinance direct fallback failed for %s: %s", symbol, exc)
    return []


@router.get(
    "/ohlcv/{symbol:path}",
    response_model=list[OHLCVBar],
    summary="Get OHLCV candlestick data for a symbol",
)
async def get_ohlcv(
    symbol: str,
    timeframe: str = "1h",
    limit: int = 100,
    user: TokenPayload = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get OHLCV data. Requires: any authenticated user. Symbol validated server-side.

    Accepts both slash-separated (XAU/USD) and concatenated (XAUUSD) forms.
    The :path converter captures the full path segment including any '/' characters
    so that un-encoded slashes in the URL are handled gracefully.
    """
    # Normalise: XAU/USD, XAU_USD, xau_usd → XAUUSD
    symbol = symbol.replace("/", "").replace("%2F", "").replace("_", "").upper()
    # Validate against the same allowed-symbol set used for order placement.
    # This prevents data leakage for unsupported instruments and keeps the
    # OHLCV endpoint consistent with the order entry allowlist.
    try:
        symbol = validate_order_symbol(symbol)
    except HTTPException:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Symbol '{symbol}' is not in the permitted instrument list.",
        ) from None

    # ── Try price engine first ────────────────────────────────────────────────
    if app_state and app_state.price_engine:
        try:
            data = await asyncio.wait_for(
                app_state.price_engine.get_ohlcv(symbol, timeframe, limit),
                timeout=25.0,
            )
            if data and len(data) >= 2:
                prices = [d.close for d in data]
                # Accept any bars with at least minimal variation; flat bars from the
                # paper engine are acceptable if no external feed is available.
                if max(prices) - min(prices) > 0.0:
                    return [
                        {
                            "timestamp": d.timestamp,
                            "open": d.open,
                            "high": d.high,
                            "low": d.low,
                            "close": d.close,
                            "volume": d.volume,
                        }
                        for d in data
                    ]
        except TimeoutError:
            logger.warning("Price engine OHLCV timed out for %s — falling back to yfinance", symbol)
        except Exception as exc:
            logger.debug("Price engine OHLCV failed for %s: %s — falling back to yfinance", symbol, exc)

    # ── Intraday bars aggregated from LIVE TICKS ──────────────────────────────
    # This is the only source that can MOVE. The bundled exports are frozen and
    # gold is deliberately absent from yfinance, so without this the chart is a
    # photograph of an export and a 60-second refetch returns the same last bar —
    # which is exactly the "candles don't move" report. Placed before the bundled
    # history because fresh tick bars beat a week-old export for the same symbol.
    #
    # Only for intraday timeframes: the exports serve 1h and coarser with years of
    # history, and tick bars start empty at process start. Serving a two-minute-old
    # "1d" bar in preference to twenty years of dailies would be the wrong trade.
    tick_bars = _live_tick_bars(symbol, timeframe, limit)
    if tick_bars:
        return tick_bars

    # ── Bundled history (every symbol, local, years deep) ─────────────────────
    # Before yfinance: these files are in the tree, need no network, and carry
    # more history than Yahoo's 730-day hourly cap. A live engine result above
    # still wins — this is the "no feed, but real history exists" path.
    bundled_bars = _bundled_history_bars(symbol, timeframe, limit)
    if bundled_bars:
        return bundled_bars

    # ── Direct yfinance fallback ──────────────────────────────────────────────
    # Used when price engine is unavailable or returns flat bars. See
    # `_yfinance_bars` (an empty configured ticker skips Yahoo entirely).
    yf_bars = await _yfinance_bars(symbol, timeframe, limit)
    if yf_bars:
        return yf_bars

    # ── Bundled deep-history CSV fallback (gold daily/weekly) ─────────────────
    # When live feeds and yfinance are both unavailable, serve real gold history
    # from the bundled CSV so daily/weekly charts still show decades of data.
    if symbol == "XAUUSD":
        csv_bars = _load_gold_history_csv(timeframe, limit)
        if csv_bars:
            logger.info("OHLCV gold CSV history: %s %s — %d bars", symbol, timeframe, len(csv_bars))
            return [{**bar, "source": "bundled_history", "historical_only": True} for bar in csv_bars]

    # All real data sources exhausted — return 503 so the frontend can display
    # a meaningful "data unavailable" state rather than rendering fake bars.
    logger.error(
        "OHLCV: all real data sources unavailable for %s %s "
        "(price engine + yfinance both failed). "
        "Configure at least one live data feed.",
        symbol,
        timeframe,
    )
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=_ohlcv_unavailable_detail(symbol, timeframe),
    )


@router.get("/signals", summary="Active trading signals from the signal engine")
async def get_trading_signals(
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Return the current active signals from the signal engine.

    Delegates to the /api/signals/active endpoint internally so the
    Dashboard polling loop gets a consistent signal shape without
    needing a separate API call.
    """
    try:
        signal_engine = getattr(app_state, "signal_engine", None) if app_state else None
        if signal_engine is not None:
            raw = getattr(signal_engine, "get_active_signals", None)
            if callable(raw):
                signals = raw()
                return {"signals": [s.to_dict() if hasattr(s, "to_dict") else s for s in (signals or [])]}
        # Fallback: read from the signals ring buffer via db_store
        from api.db_store import db_get

        cached = db_get("signals:active") or []
        return {"signals": cached}
    except Exception as exc:
        # `{"signals": []}` is read as "the model sees nothing today". The strategy engine being
        # unreadable is a different fact, and the caller who acts on it is either sitting out a
        # move or, worse, trusting that nothing was missed. The refusal is the honest answer; the
        # empty list stays for a real empty result.
        logger.error("get_trading_signals: unreadable: %s", exc, exc_info=True)
        raise unavailable_read("the trading signals", exc, control="get_trading_signals") from exc


@router.get("/brain-state")
async def get_brain_state(
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Get AI brain state. Returns a graceful fallback when brain is not yet initialised."""
    if app_state and app_state.brain:
        try:
            raw = app_state.brain.state.to_dict()
            # Normalise to the shape the frontend expects:
            #   mode            — human-readable operating mode
            #   status          — same as mode (alias)
            #   active_strategies — list of active strategy names
            #   confidence      — overall confidence score 0-1
            #   updated_at      — ISO timestamp
            system_state = raw.get("system_state", "running")
            # Derive active strategies from brain if available
            active_strategies: list[str] = []
            try:
                strats = getattr(app_state.brain, "active_strategies", None)
                if strats:
                    active_strategies = (
                        [getattr(s, "name", str(s)) for s in strats]
                        if not isinstance(strats, list)
                        else [s if isinstance(s, str) else getattr(s, "name", str(s)) for s in strats]
                    )
            except Exception:  # nosec B110  # noqa: S110
                pass
            # Confidence only if the brain reports one in [0, 1]. Until 2026-12-07
            # this was 1 - latency_ms/1000 (a speed, not a confidence), or 0.75
            # when no latency was reported — a figure nobody measured.
            confidence: float | None = None
            confidence_reason: str | None = "the brain reports no confidence"
            reported = raw.get("confidence")
            if (
                isinstance(reported, (int, float))
                and not isinstance(reported, bool)
                and math.isfinite(reported)
                and 0.0 <= reported <= 1.0
            ):
                confidence = float(reported)
                confidence_reason = None
            return {
                **raw,
                "mode": system_state,
                "status": system_state,
                "active_strategies": active_strategies,
                "confidence": confidence,
                "confidence_reason": confidence_reason,
                "updated_at": (
                    datetime.fromtimestamp(raw.get("timestamp", 0), tz=UTC).isoformat()
                    if raw.get("timestamp")
                    else datetime.now(UTC).isoformat()
                ),
            }
        except Exception as _exc:
            logger.debug("brain state serialisation failed: %s", _exc)

    # Graceful fallback — brain not yet initialised (paper mode / startup)
    return {
        "status": "initialising",
        "mode": "paper",
        "active_strategies": [],
        "confidence": None,
        "confidence_reason": "the brain is not initialised",
        "updated_at": datetime.now(UTC).isoformat(),
        "note": "Brain not yet initialised — paper trading mode",
    }


@router.post("/paper/start", status_code=202)
async def start_paper_trading(
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Activate paper trading mode for the authenticated user.

    Sets BROKER_TYPE=paper in the session context and initialises a
    paper account with the default starting balance if one does not
    already exist. Called from the onboarding flow.
    """
    from api.db_store import db_get, db_set

    paper_key = f"paper:account:{user.sub}"
    existing = db_get(paper_key)
    if existing:
        return {"status": "already_active", "account": existing}

    account = {
        "user_id": user.sub,
        "balance": float(os.getenv("PAPER_STARTING_BALANCE", "100000")),
        "currency": "USD",
        "mode": "paper",
        "activated_at": datetime.now(timezone.utc).isoformat(),
    }
    db_set(paper_key, account, changed_by="trading_api")
    logger.info("Paper trading activated for user=%s", user.sub)
    return {"status": "activated", "account": account}


@router.post("/paper/stop", status_code=200)
async def stop_paper_trading(
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Deactivate paper trading mode for the authenticated user.

    Removes the paper account session key so a fresh session can be
    started via /paper/start. Does not delete trade history.
    """
    from api.db_store import db_delete, db_get

    paper_key = f"paper:account:{user.sub}"
    existing = db_get(paper_key)
    if not existing:
        return {"status": "not_active"}

    db_delete(paper_key)
    logger.info("Paper trading deactivated for user=%s", user.sub)
    return {"status": "deactivated"}


@router.post("/emergency-stop")
async def emergency_stop(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Trigger emergency stop — halts all trading immediately.

    Requires: role >= 'admin'. Logs the triggering user for audit trail.
    """
    # Activate the global kill switch FIRST. This is the hard halt that the
    # order-placement path (_check_kill_switch) actually enforces — calling
    # brain.emergency_stop() alone only sets a brain-internal flag and does
    # NOT block new orders from being accepted.
    ks = _get_kill_switch()
    if ks is not None:
        ks.activate(reason=f"Emergency stop triggered by user={user.sub}")

    # Also signal the decision brain to halt its loop, when available.
    if app_state and app_state.brain:
        app_state.brain.emergency_stop()

    if ks is None and (not app_state or not app_state.brain):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No kill switch or brain available to halt trading",
        )

    logger.critical(
        "Emergency stop triggered by user=%s — kill_switch_active=%s",
        user.sub,
        ks.is_active() if ks is not None else False,
    )
    return {
        "status": "emergency_stop_triggered",
        "triggered_by": user.sub,
        "kill_switch_active": ks.is_active() if ks is not None else False,
    }


# ── Trade history ─────────────────────────────────────────────────────────────

_TRADE_CSV_FIELDS = [
    "trade_id",
    "symbol",
    "side",
    "quantity",
    "entry_price",
    "exit_price",
    "realized_pnl",
    "commission",
    "status",
    "strategy",
    "entry_time",
    "exit_time",
]


def _trade_identity(t: Any) -> str:
    """Stable identity for dedupe — ``trade_id`` when present, else the row id."""
    return str(getattr(t, "trade_id", None) or getattr(t, "id", "") or "")


def _trade_sort_key(t: Any) -> float:
    """``entry_time`` as a comparable UTC timestamp; a missing time sorts oldest.

    Broker trades carry timezone-aware datetimes and DB rows naive ones (SQLite
    has no tz), so both are normalised to a POSIX timestamp before comparing —
    a bare ``sorted`` would raise ``TypeError`` on the mixed pair.
    """
    import datetime as _dt

    et = getattr(t, "entry_time", None)
    if et is None:
        return float("-inf")
    try:
        if getattr(et, "tzinfo", None) is None:
            et = et.replace(tzinfo=_dt.UTC)
        return et.timestamp()
    except Exception:  # nosec B110
        return float("-inf")


def _normalise_symbol_filter(symbol: str | None) -> str | None:
    """Canonicalise a symbol filter (``xau/usd`` → ``XAUUSD``), or None."""
    if not symbol:
        return None
    try:
        from utils.symbol import canonical as _canonical

        return _canonical(symbol.strip())
    except Exception:
        return symbol.strip().upper().replace("/", "").replace("_", "").replace("-", "")


def _merge_trade_sources(
    session_trades: list,
    db_trades: list,
    symbol: str | None,
    limit: int,
    offset: int,
) -> list:
    """Merge the broker's session-local closed trades with the durable ledger.

    The paper broker keeps closed trades in a session-local list; the
    ``trades`` table is the ledger that survives a restart. One must not
    shadow the other: rows are deduplicated by identity (the session object
    wins, it is the one the broker just executed), sorted newest-first, and
    only then paginated — slicing either source alone would drop rows the
    other source holds inside the window.
    """
    merged: dict[str, object] = {}
    for t in db_trades:
        tid = _trade_identity(t)
        if tid:
            merged[tid] = t
    for t in session_trades:  # session object wins on collision
        tid = _trade_identity(t)
        if tid:
            merged[tid] = t
    rows = list(merged.values())
    sym = _normalise_symbol_filter(symbol)
    if sym:
        rows = [t for t in rows if _normalise_symbol_filter(getattr(t, "symbol", "") or "") == sym]
    rows.sort(key=_trade_sort_key, reverse=True)
    return rows[offset : offset + limit]


async def _query_trades(user_id: str, symbol: str | None, limit: int, offset: int) -> list:
    """Fetch the user's trades from BOTH the live broker session and the DB.

    An isolated (per-user paper) account used to return ONLY the broker's
    session-local list, so every restart wiped the visible history even
    though the ledger row was safely committed. Both sources are now read and
    merged; the symbol filter applies on both paths.
    """
    resolution = await _resolve_account(user_id)

    session_trades: list = []
    if resolution.isolated and hasattr(resolution.broker, "get_closed_trades"):
        try:
            raw = await _call_on(resolution.broker, "get_closed_trades")
            session_trades = list(raw or [])
        except Exception as exc:
            logger.warning("Session trade history unavailable: %s", exc)

    db_trades: list = []
    try:
        from database.async_connection import _default_pool as _async_pool
        from database.repositories.trade_repository import TradeRepository as _TradeRepo

        if _async_pool is None:
            raise RuntimeError("Async DB pool not initialised")
        # Fetch enough rows to paginate AFTER the merge — the two sources
        # interleave by entry_time, so a pre-merge slice can skip rows.
        fetch = min(max(offset + limit, limit), 5000)
        async with _async_pool.session() as _db:
            # Repository is stateless — pass session as first positional arg.
            repo = _TradeRepo()
            db_trades = list(
                await repo.get_by_user(
                    _db,
                    user_id=user_id,
                    symbol=_normalise_symbol_filter(symbol),
                    limit=fetch,
                )
            )
    except Exception as exc:
        logger.warning("Trade history DB query failed: %s", exc)

    return _merge_trade_sources(session_trades, db_trades, symbol, limit, offset)


def _trade_to_dict(t: Any) -> dict[str, Any]:
    raw_status = getattr(t, "status", "")
    status_str = raw_status.value if hasattr(raw_status, "value") else str(raw_status or "")
    entry_time = getattr(t, "entry_time", None)
    exit_time = getattr(t, "exit_time", None)
    # quantity: prefer entry_quantity (canonical column), fall back to size or quantity
    qty = getattr(t, "entry_quantity", None) or getattr(t, "size", None) or getattr(t, "quantity", None) or 0
    trade_id_val = getattr(t, "trade_id", None) or str(getattr(t, "id", ""))
    entry_time_str = (
        entry_time.isoformat() if entry_time is not None and hasattr(entry_time, "isoformat") else str(entry_time or "")
    )
    exit_time_str = (
        exit_time.isoformat() if exit_time is not None and hasattr(exit_time, "isoformat") else str(exit_time or "")
    )
    qty_float = float(qty or 0)

    # Duration in minutes between entry and exit
    duration_minutes: int | None = None
    try:
        import datetime as _dt

        _e = (
            entry_time
            if hasattr(entry_time, "timestamp")
            else _dt.datetime.fromisoformat(entry_time_str)
            if entry_time_str
            else None
        )
        _x = (
            exit_time
            if hasattr(exit_time, "timestamp")
            else _dt.datetime.fromisoformat(exit_time_str)
            if exit_time_str
            else None
        )
        if _e and _x:
            duration_minutes = max(0, int((_x - _e).total_seconds() / 60))
    except Exception:  # nosec B110  # noqa: S110
        pass

    return {
        # Canonical keys (backend / CSV)
        "trade_id": trade_id_val,
        "symbol": getattr(t, "symbol", "") or "",
        "side": getattr(t, "side", "") or "",
        "quantity": qty_float,
        "entry_price": float(getattr(t, "entry_price", 0) or 0),
        "exit_price": float(t.exit_price) if getattr(t, "exit_price", None) is not None else None,
        "realized_pnl": float(getattr(t, "realized_pnl", 0) or 0),
        "commission": float(getattr(t, "commission", 0) or 0),
        "status": status_str,
        "strategy": getattr(t, "strategy", "") or "",
        "entry_time": entry_time_str,
        "exit_time": exit_time_str,
        # Frontend-expected aliases — kept alongside the canonical keys for
        # backward compatibility.  Trade.tsx uses `id`, `size`, `opened_at`,
        # `closed_at`; Trading.tsx uses `size`; Portfolio.tsx uses `id`,
        # `opened_at`, `closed_at`.  Removing either set would break one of
        # those pages, so both are emitted here.
        "id": trade_id_val,
        "size": qty_float,
        "opened_at": entry_time_str,
        "closed_at": exit_time_str,
        "duration_minutes": duration_minutes,
    }


@router.get("/trades")
async def get_trade_history(
    user: TokenPayload = Depends(get_current_user),
    symbol: str | None = Query(None, max_length=20),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> Any:
    """
    Return paginated trade history for the authenticated user.

    Query params:
      symbol  — filter by symbol (optional)
      limit   — max rows (1–1000, default 100)
      offset  — pagination offset
    """
    trades = await _query_trades(user.sub, symbol, limit, offset)
    return {
        "trades": [_trade_to_dict(t) for t in trades],
        "count": len(trades),
        "offset": offset,
        "limit": limit,
    }


@router.get("/trades/export")
async def export_trade_history_csv(
    user: TokenPayload = Depends(get_current_user),
    symbol: str | None = Query(None, max_length=20),
    limit: int = Query(10000, ge=1, le=100000),
) -> Any:
    """
    Download trade history as a CSV file.

    Query params:
      symbol  — filter by symbol (optional)
      limit   — max rows (default 10 000)

    Returns: application/csv attachment.
    """
    trades = await _query_trades(user.sub, symbol, limit, offset=0)

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_TRADE_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for t in trades:
        writer.writerow(_trade_to_dict(t))

    buf.seek(0)
    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    sym_part = f"_{symbol.upper()}" if symbol else ""
    filename = f"hopefx_trades{sym_part}_{ts}.csv"

    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Models expected by tests ──────────────────────────────────────────────────


class StrategyCreateRequest(BaseModel):
    name: str
    symbol: str = "XAUUSD"
    timeframe: str = "1h"
    strategy_type: str = "ma_crossover"
    parameters: dict | None = None
    enabled: bool = True
    risk_per_trade: float = 1.0


class StrategyResponse(BaseModel):
    id: str
    name: str
    symbol: str
    timeframe: str
    strategy_type: str
    type: str = ""  # alias for strategy_type used by some tests
    enabled: bool
    parameters: dict | None = None

    def model_post_init(self, __context: Any) -> None:  # pylint: disable=arguments-differ
        if not self.type:
            object.__setattr__(self, "type", self.strategy_type)


class SignalResponse(BaseModel):
    id: str
    symbol: str
    direction: str
    confidence: float
    entry_price: float
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    notes: str | None = None
    timestamp: str
    source: str = "strategy_brain"


class PositionSizeRequest(BaseModel):
    entry_price: float
    stop_loss_price: float | None = None
    confidence: float = 1.0
    symbol: str = "XAUUSD"
    account_equity: float = 100_000.0
    risk_pct: float = 0.01


class PositionSizeResponse(BaseModel):
    size: float
    risk_amount: float
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    notes: str | None = None


# ── In-memory strategy store for test endpoints ───────────────────────────────
import uuid as _uuid

_strategy_store: dict[str, dict] = {}


def _resolve(strategy_id: str) -> str | None:
    """Return the store key for a strategy_id, or None if not found."""
    if strategy_id in _strategy_store:
        return strategy_id
    for k, v in _strategy_store.items():
        if v.get("name") == strategy_id:
            return k
    return None


def _resolve_strategy_key(strategy_id: str) -> str | None:
    """Alias for _resolve — kept for clarity at call sites."""
    return _resolve(strategy_id)


def _compute_max_drawdown(values: list[float]) -> float:
    """Return the maximum drawdown fraction from a sequence of equity values."""
    peak = values[0] if values else 0.0
    max_dd = 0.0
    for v in values:
        peak = max(peak, v)
        dd = (peak - v) / peak if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
    return max_dd


def _register_strategy_crud(r: Any) -> None:
    """Register strategy list/create/get/delete/start/stop routes."""
    from fastapi import HTTPException

    @r.get("/strategies")
    def list_strategies(user: TokenPayload = Depends(get_current_user)) -> Any:
        return list(_strategy_store.values())

    @r.post("/strategies", status_code=201)
    def create_strategy(req: StrategyCreateRequest, user: TokenPayload = Depends(require_role("trader"))) -> Any:
        _KNOWN = {
            "ma_crossover",
            "rsi",
            "macd",
            "bollinger_bands",
            "ema_crossover",
            "breakout",
            "stochastic",
            "mean_reversion",
            "smc_ict",
            "strategy_brain",
        }
        if req.strategy_type not in _KNOWN:
            raise HTTPException(400, f"Unknown strategy type: {req.strategy_type}") from None
        sid = str(_uuid.uuid4())[:8]
        record = {
            "id": sid,
            "name": req.name,
            "symbol": req.symbol,
            "timeframe": req.timeframe,
            "strategy_type": req.strategy_type,
            "type": req.strategy_type,
            "enabled": req.enabled,
            "parameters": req.parameters,
            "risk_per_trade": req.risk_per_trade,
        }
        _strategy_store[sid] = record
        return record

    @r.get("/strategies/{strategy_id}")
    def get_strategy(strategy_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
        key = _resolve(strategy_id)
        if key is None:
            raise HTTPException(404, "Strategy not found") from None
        return _strategy_store[key]

    @r.delete("/strategies/{strategy_id}")
    def delete_strategy(strategy_id: str, user: TokenPayload = Depends(require_role("admin"))) -> Any:
        key = _resolve(strategy_id)
        if key is None:
            raise HTTPException(404, "Strategy not found") from None
        del _strategy_store[key]
        return {"status": "deleted"}

    @r.post("/strategies/{strategy_id}/start")
    def start_strategy(strategy_id: str, user: TokenPayload = Depends(require_role("trader"))) -> Any:
        key = _resolve_strategy_key(strategy_id)
        if key is None:
            raise HTTPException(404, "Strategy not found") from None
        _strategy_store[key]["enabled"] = True
        return {"status": "started", "strategy_id": strategy_id}

    @r.post("/strategies/{strategy_id}/stop")
    def stop_strategy(strategy_id: str, user: TokenPayload = Depends(require_role("trader"))) -> Any:
        key = _resolve_strategy_key(strategy_id)
        if key is None:
            raise HTTPException(404, "Strategy not found") from None
        _strategy_store[key]["enabled"] = False
        return {"status": "stopped", "strategy_id": strategy_id}


def _register_risk_performance_routes(r: Any) -> None:
    """Register position-size, risk-metrics, and performance routes."""
    from fastapi import HTTPException
    import math as _math

    @r.post("/position-size")
    def calculate_position_size(req: PositionSizeRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
        risk_per_unit = (
            (req.entry_price - req.stop_loss_price)
            if (req.stop_loss_price and req.stop_loss_price < req.entry_price)
            else req.entry_price * 0.01
        )
        risk_amount = req.account_equity * req.risk_pct * req.confidence
        fomc_multiplier = 1.0
        try:
            from api.calendar import _fomc_regime_override

            if _fomc_regime_override.get("active"):
                fomc_multiplier = _fomc_regime_override.get("position_size_multiplier", 1.0)
        except Exception as exc:
            logger.debug("FOMC regime multiplier unavailable, using 1.0: %s", exc)

        size = (risk_amount / risk_per_unit if risk_per_unit > 0 else 0.0) * fomc_multiplier
        tp = req.entry_price + risk_per_unit * 2 if req.stop_loss_price else None
        return PositionSizeResponse(
            size=round(size, 4),
            risk_amount=round(risk_amount * fomc_multiplier, 2),
            stop_loss_price=req.stop_loss_price,
            take_profit_price=tp,
        )

    @r.get("/risk-metrics")
    def get_risk_metrics(user: TokenPayload = Depends(get_current_user)) -> Any:
        try:
            broker = getattr(app_state, "broker", None)
            if broker is None:
                raise AttributeError("no broker")
            # Use sync helper when available (PaperTradingBroker), otherwise
            # fall back to asyncio.run for async-only brokers.
            if hasattr(broker, "_get_account_info_sync"):
                account = broker._get_account_info_sync()
            else:
                account = (
                    asyncio.run(broker.get_account_info())
                    if asyncio.iscoroutinefunction(broker.get_account_info)
                    else broker.get_account_info()
                )
            if hasattr(broker, "_get_positions_sync"):
                positions = broker._get_positions_sync()
            elif hasattr(broker, "get_positions"):
                _pos = broker.get_positions()
                positions = asyncio.run(_pos) if asyncio.iscoroutine(_pos) else _pos
            else:
                positions = []

            # Daily PnL: sum unrealised PnL across open positions
            daily_pnl = sum(getattr(p, "unrealized_pnl", 0.0) or 0.0 for p in positions)
            margin_used = float(getattr(account, "margin_used", 0.0) or 0.0)
            max_dd = 0.0
            # Bound unconditionally: `history` only exists inside the guard below, and the first
            # draft of this flag read it from outside and raised NameError for exactly the brokers
            # whose drawdown is unmeasured — which is the case the flag exists to report.
            drawdown_measured = False
            if hasattr(broker, "get_equity_history"):
                history = broker.get_equity_history()
                if history:
                    max_dd = _compute_max_drawdown([v for _, v in history])
                    drawdown_measured = True
            open_count = len(positions)
            risk_score = min(100.0, round(max_dd * 100 * 2 + open_count * 5, 1))
            return {
                "daily_pnl": round(daily_pnl, 2),
                "max_drawdown": round(max_dd * 100, 3),
                "open_positions": open_count,
                "margin_used": round(margin_used, 2),
                "risk_score": risk_score,
                # `max_dd` starts at 0.0 and is only replaced when the broker exposes an equity
                # history, so a broker without `get_equity_history` used to be indistinguishable
                # from a perfectly flat account — and `risk_score` above is `max_dd * 100 * 2 +
                # open_count * 5`, i.e. it silently drops its own drawdown term. The flag is the
                # cheapest thing that makes the derived number readable: the field stays a float so
                # no consumer's rendering changes.
                "drawdown_measured": drawdown_measured,
            }
        except Exception as exc:
            # Every number in this payload is a limit somebody is being judged against, and all
            # five were invented as zero by this `except`. A risk page reading "drawdown 0.0, risk
            # score 0.0" during an outage is an all-clear nobody measured — which is why `GET /risk`
            # in this same module answers `{"available": false, "reason": ...}` instead (the alias
            # was repaired, the primary route was not). The zeros are gone; the reason is here.
            #
            # `logger.debug` was also below production's level, so the outage left neither an answer
            # nor a trace. WARNING, because an operator watching a risk dashboard is the audience.
            logger.warning("get_risk_metrics: unreadable: %s", exc, exc_info=True)
            raise unavailable_read("the risk metrics", exc, control="get_risk_metrics") from exc

    @r.get("/performance/summary")
    async def get_performance_summary(user: TokenPayload = Depends(get_current_user)) -> Any:
        """Authenticated account metrics, backed by visible personal trades."""
        from api.performance import _personal_equity_and_trades

        points, trades = await _personal_equity_and_trades(user.sub)
        if not points:
            return {
                "total_trades": 0,
                "total_return_pct": None,
                "win_rate": None,
                "sharpe_ratio": None,
                "sortino_ratio": None,
                "max_drawdown_pct": None,
                "profit_factor": None,
                "avg_trade_pnl": None,
                "best_trade": None,
                "worst_trade": None,
                "cvar_95": None,
                "period_days": None,
                "total_strategies": 0,
            }

        pnls = [float(t.realized_pnl) for t in trades]
        starting = points[0].equity
        gains = sum(p for p in pnls if p > 0)
        losses = -sum(p for p in pnls if p < 0)
        returns = [p / starting for p in pnls] if starting > 0 else []
        sharpe = sortino = cvar = None
        if len(returns) >= 10:
            mean = sum(returns) / len(returns)
            variance = sum((r - mean) ** 2 for r in returns) / len(returns)
            std = _math.sqrt(variance)
            sharpe = round(mean / std * _math.sqrt(252), 3) if std > 0 else None
            from analytics.ratios import downside_deviation

            downside = downside_deviation(returns)
            sortino = round(mean / downside * _math.sqrt(252), 3) if downside > 0 else None
        if len(returns) >= 20:
            worst = sorted(returns)[: max(1, int(len(returns) * 0.05))]
            cvar = round(abs(sum(worst) / len(worst)), 6)
        return {
            "total_return_pct": (round((points[-1].equity - starting) / starting * 100, 4) if starting > 0 else None),
            "sharpe_ratio": sharpe,
            "sortino_ratio": sortino,
            "max_drawdown_pct": round(abs(min(p.drawdown for p in points)) * 100, 3),
            "win_rate": round(sum(p > 0 for p in pnls) / len(pnls) * 100, 2) if pnls else None,
            "profit_factor": round(gains / losses, 3) if losses > 0 else None,
            "total_trades": len(trades),
            "avg_trade_pnl": round(sum(pnls) / len(pnls), 2) if pnls else None,
            "best_trade": max(pnls) if pnls else None,
            "worst_trade": min(pnls) if pnls else None,
            "cvar_95": cvar,
            "period_days": max(
                1,
                (datetime.fromisoformat(points[-1].timestamp) - datetime.fromisoformat(points[0].timestamp)).days,
            ),
            "total_strategies": len({t.strategy for t in trades}),
        }

    @r.get("/performance/{strategy_id}")
    def get_strategy_performance(strategy_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
        key = _resolve(strategy_id)
        if key is None:
            raise HTTPException(404, "Strategy not found")
        # No per-strategy performance source is read here. Until 2026-12-07 this
        # answered every strategy with a hard-coded flat record (0.0 return,
        # 0.0 Sharpe, 0 trades), shaped exactly like a measurement.
        return {
            "strategy_id": strategy_id,
            "measured": False,
            "reason": "per-strategy performance is not recorded; see /trading/performance/summary",
            "total_return": None,
            "sharpe_ratio": None,
            "max_drawdown": None,
            "win_rate": None,
            "total_trades": None,
        }


def _make_strategy_router() -> APIRouter:
    """Return a sub-router with strategy CRUD, position-size, and performance endpoints."""
    from fastapi import APIRouter

    _r = APIRouter()
    _register_strategy_crud(_r)
    _register_risk_performance_routes(_r)
    return _r


# Register the sub-router on the module-level router
try:
    router.include_router(_make_strategy_router())
except Exception:  # nosec B110 — strategy sub-router registration failure is non-fatal at import time
    logger.exception("Failed to register strategy sub-router")


# ── /trading/risk — alias for /trading/risk-metrics ──────────────────────────
# Frontend chart-api.ts calls GET /trading/risk; backend registered the
# endpoint as /trading/risk-metrics inside the strategy sub-router.


async def get_account_risk_snapshot(user: TokenPayload) -> dict[str, Any]:
    """Return the authoritative account-risk snapshot for *user*.

    Request handlers must not read ``app_state.broker`` directly: that object is
    the deployment book and is shared by every caller on a live venue. Resolve
    through ``AccountRegistry`` first so an isolated paper account stays
    isolated, while a configured live venue deliberately reports its one real
    account.  This is the provider used by both the trading alias and AI Core
    Presence; a missing or unreadable account remains unavailable rather than a
    fabricated flat account.
    """
    resolution = await _resolve_account(user.sub)
    broker = resolution.broker
    if broker is None:
        raise LookupError(resolution.reason or "account provider is unavailable")

    account_call = broker.get_account_info()
    account = await account_call if asyncio.iscoroutine(account_call) else account_call
    raw_balance = getattr(account, "balance", None)
    if raw_balance is None:
        raise LookupError("the broker account reports no balance")
    balance = float(raw_balance)
    # Zero is a real reading (an emptied account); only negative or non-finite is invalid.
    if not math.isfinite(balance) or balance < 0:
        raise LookupError("the broker account reports a negative or invalid balance")
    raw_equity = getattr(account, "equity", None)
    equity = balance if raw_equity is None else float(raw_equity)
    if not math.isfinite(equity) or equity < 0:
        raise LookupError("the broker account reports invalid equity")

    margin_used = float(getattr(account, "margin_used", 0.0) or 0.0)
    daily_pnl = float(getattr(account, "daily_pnl", 0.0) or 0.0)

    max_dd = 0.0
    # 0.0 is also what an account with no equity curve reports; say which it is.
    drawdown_measured = False
    history = broker.get_equity_history() if hasattr(broker, "get_equity_history") else []
    if history:
        values = [float(value) for _, value in history if value is not None]
        if len(values) >= 2:
            drawdown_measured = True
            peak = values[0]
            for value in values:
                peak = max(peak, value)
                drawdown = (peak - value) / peak if peak > 0 else 0.0
                max_dd = max(max_dd, drawdown)

    positions_call = broker.get_positions() if hasattr(broker, "get_positions") else []
    positions = await positions_call if asyncio.iscoroutine(positions_call) else positions_call
    open_count = len(positions or [])
    try:
        kill_switch = bool((ks := _get_kill_switch()) and ks.is_active())
    except Exception:  # nosec B110 — an unavailable optional kill switch is not a live signal
        kill_switch = False

    return {
        "daily_pnl": round(daily_pnl, 2),
        "daily_pnl_pct": round((daily_pnl / balance * 100) if balance > 0 else 0.0, 4),
        "max_drawdown": round(max_dd * 100, 3),
        "drawdown_measured": drawdown_measured,
        "open_positions": open_count,
        "margin_used": round(margin_used, 2),
        "open_risk_pct": round((margin_used / equity * 100) if equity > 0 else 0.0, 3),
        "kill_switch": kill_switch,
        "risk_score": min(100.0, round(max_dd * 100 * 2 + open_count * 5, 1)),
        "balance": round(balance, 2),
        "equity": round(equity, 2),
        "available": True,
        "account_id": getattr(account, "account_id", None) or getattr(account, "id", None) or user.sub,
        "isolated": bool(resolution.isolated),
        "provider": type(broker).__name__,
    }


@router.get("/risk", response_model=None, summary="Risk metrics snapshot")
async def get_risk_alias(user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Fast risk metrics snapshot — returns immediately from in-memory broker state.
    No blocking I/O.

    ``available`` says whether these are measurements. Until 2026-10-02 a failed
    read (or no broker) returned all zeros, byte-identical to a flat account
    with no positions, and a real balance of 0.0 was reported as 100,000
    (``x or 100_000.0`` treats zero as missing). The AI assistant's
    ``risk_status`` tool reads this route, so whatever it says is repeated to a
    user as fact. The zero fields are kept on the unavailable path so nothing
    that renders them breaks; ``available: false`` and ``reason`` say they are
    not readings.
    """

    try:
        return await get_account_risk_snapshot(user)
    except Exception as exc:
        if isinstance(exc, LookupError):
            # An API-only deployment has no broker by design; this route is
            # polled, so that case is not a warning.
            logger.debug("GET /trading/risk unavailable: %s", exc)
            reason = str(exc)
        else:
            logger.warning("GET /trading/risk: risk snapshot could not be read (%s)", type(exc).__name__)
            reason = f"risk snapshot unavailable ({type(exc).__name__})"
        return {
            "available": False,
            "reason": reason,
            "daily_pnl": 0.0,
            "daily_pnl_pct": 0.0,
            "max_drawdown": 0.0,
            "open_positions": 0,
            "margin_used": 0.0,
            "open_risk_pct": 0.0,
            "kill_switch": False,
            "risk_score": 0.0,
            "balance": 0.0,
            "equity": 0.0,
        }


# ── /trading/ai-analysis ──────────────────────────────────────────────────────
# Frontend chart-api.ts POSTs a ChartClickContext and expects an AIAnalysis
# response: id, timestamp, context, regime, summary, keyDrivers, etc.


_AI_ANALYSIS_RATE: dict[str, list[float]] = {}  # user_id → monotonic timestamps
_AI_ANALYSIS_MAX_PER_MIN = int(os.getenv("AI_ANALYSIS_RATE_PER_MIN", "30"))


def _ai_analysis_rate_limit(user_id: str) -> None:
    """Bound chart-click analyses per user per minute.

    Each analysis loads 200 bars and runs a model. The endpoint previously had
    no limit at all — only ``get_current_user`` — while the order endpoints next
    to it carry ``_order_rate_limit_dep``. A user dragging across a chart could
    issue one uncached 25-second-timeout fetch per click into the shared
    executor pool.
    """
    import time as _t

    now = _t.monotonic()
    hits = [t for t in _AI_ANALYSIS_RATE.get(user_id, []) if now - t < 60.0]
    if len(hits) >= _AI_ANALYSIS_MAX_PER_MIN:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Chart analysis is limited to {_AI_ANALYSIS_MAX_PER_MIN} requests per minute.",
        )
    hits.append(now)
    _AI_ANALYSIS_RATE[user_id] = hits


@router.post("/ai-analysis", response_model=None, summary="AI chart-click analysis")
async def get_ai_analysis(context: dict[str, Any], user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Accept a ChartClickContext payload and return an AIAnalysis object.

    Delegates to ``analysis.chart_analysis``: OHLCV from the platform price
    engine, a real ``InferenceEngine`` prediction with calibrated confidence and
    model version, feature importances from the loaded model, and the data
    quality and drift gates surfaced as warnings.

    This handler used to hold 230 lines of hand-rolled indicator maths and no ML
    at all. See ``analysis/chart_analysis.py`` for what was wrong with it.
    """
    from analysis.chart_analysis import ChartClickContext, analyze

    _ai_analysis_rate_limit(user.sub)

    ctx = ChartClickContext.model_validate(context)
    return await analyze(ctx, app_state)


# ── Regime status endpoint ────────────────────────────────────────────────────


def _ema(values: list[float], alpha: float) -> float:
    """Exponential moving average over *values*, oldest first.

    Seeded on the oldest value and folded forward, so the newest bar carries the
    full ``alpha`` and each earlier one decays by ``1 - alpha``.

    This was written as ``ema = closes[-1]`` followed by
    ``for c in reversed(window)``, which walks newest -> oldest. In that
    recurrence the value folded in LAST carries the full coefficient, so the
    weighting was inverted end to end and the oldest bar in a 20-bar window
    weighed 7.4x the newest (0.10000 against 0.01351). The regime badge's
    classification still came out right — the EMA still sat below price in an
    uptrend — but it lagged far more than a 20-period EMA should, and the
    confidence figure shown to the trader was derived from a spread that was not
    the spread between a 20- and a 50-period EMA (F125).
    """
    if not values:
        return 0.0
    ema = values[0]
    for value in values[1:]:
        ema = ema * (1 - alpha) + value * alpha
    return ema


#: Bars the classifier needs before it measures anything.
_REGIME_MIN_BARS = 20
#: Newest bar older than this is a past market, not the current regime. Three
#: days, as in ``ml.cached_series.DEFAULT_STALE_AFTER``, so a weekend is not an alarm.
_REGIME_STALE_AFTER_S = 3 * 86400


def _bar_epoch(ts: Any) -> float | None:
    """A bar's timestamp as epoch seconds, whatever shape the source sent."""
    if isinstance(ts, int | float) and math.isfinite(ts):
        return float(ts) / 1000.0 if ts > 1e12 else float(ts)
    if isinstance(ts, datetime):
        return (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).timestamp()
    if isinstance(ts, str):
        try:
            d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return None
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    return None


def _regime_usable(bars: Any) -> list[dict]:
    return [b for b in bars or [] if isinstance(b, dict) and all(k in b for k in ("high", "low", "close"))]


def _regime_staleness(usable: list[dict], source: str) -> str | None:
    """Why this candidate is not the current market, or ``None`` when it is."""
    last_ts = _bar_epoch(usable[-1].get("timestamp"))
    if last_ts is None:
        return f"{len(usable)} bars from {source} carry no usable timestamp, so their age is unknown"
    age_s = time.time() - last_ts
    if age_s > _REGIME_STALE_AFTER_S:
        as_of = datetime.fromtimestamp(last_ts, tz=timezone.utc).isoformat()
        return f"newest bar from {source} is {age_s / 86400:.0f} days old (as of {as_of})"
    return None


async def _regime_bars(symbol: str, user: TokenPayload) -> tuple[list[dict], str, str | None, str | None]:
    """Current spot bars for the regime, judged fresh per candidate.

    Candidates, in order: ``GET /trading/ohlcv``'s chain (price engine, live tick
    bars, the approved bundled exports, the configured yfinance ticker) at 1h,
    then at 1d. Each candidate must have ``_REGIME_MIN_BARS`` usable bars AND a
    newest bar younger than ``_REGIME_STALE_AFTER_S``; a stale one is skipped
    with its reason and the next is tried. Until 2026-12-07 freshness was judged
    only after the first candidate with enough bars had been chosen, so a stale
    hourly export ended the search without trying daily bars or a live source.

    ``get_ohlcv`` serves a bundled export before yfinance, so when the export it
    returned is stale the symbol's configured yfinance ticker is asked directly
    for the same timeframe. XAUUSD has no yfinance ticker by design, so COMEX
    futures (``GC=F``) can never stand in for spot here (CLAUDE.md, "Do not put
    a yfinance ticker back").

    Returns ``(bars, source, reason, timeframe)``. ``reason`` is ``None`` only
    for fresh bars. When every candidate fails, the first stale candidate (if
    any) is returned with the combined reason, so the caller can still report
    how old the newest bar it saw was.
    """
    reasons: list[str] = []
    stale: tuple[list[dict], str, str] | None = None
    for timeframe in ("1h", "1d"):
        try:
            bars = await get_ohlcv(symbol, timeframe=timeframe, limit=100, user=user)
        except HTTPException as exc:
            detail = exc.detail
            msg = detail.get("message") if isinstance(detail, dict) else str(detail)
            reasons.append(f"{timeframe}: {msg}")
            continue
        except Exception as exc:  # a broken source is unmeasured, not a default regime
            logger.warning("regime: %s spot bars failed for %s: %s", timeframe, symbol, exc)
            reasons.append(f"{timeframe}: the bar sources failed ({type(exc).__name__})")
            continue
        usable = _regime_usable(bars)
        if len(usable) < _REGIME_MIN_BARS:
            reasons.append(f"{timeframe}: {len(usable)} usable bars")
            continue
        source = str(usable[-1].get("source") or "price_engine")
        why = _regime_staleness(usable, source)
        if why is None:
            return usable, source, None, timeframe
        reasons.append(f"{timeframe}: {why}")
        if stale is None:
            stale = (usable, source, timeframe)
        if source != "bundled_history":
            continue
        # The export is frozen; a configured live source may be current.
        try:
            live = _regime_usable(await _yfinance_bars(symbol, timeframe, 100))
        except Exception as exc:
            logger.warning("regime: %s yfinance bars failed for %s: %s", timeframe, symbol, exc)
            live = []
        if len(live) < _REGIME_MIN_BARS:
            continue
        live = [{**b, "source": "yfinance"} for b in live]
        why_live = _regime_staleness(live, "yfinance")
        if why_live is None:
            return live, "yfinance", None, timeframe
        reasons.append(f"{timeframe}: {why_live}")
    reason = f"No current spot bars for {symbol}: " + "; ".join(reasons)
    if stale is not None:
        return stale[0], stale[1], reason, stale[2]
    return [], "", reason, None


@router.get("/regime", response_model=None, summary="Current market regime and active strategy")
async def get_regime_status(
    symbol: str = "XAUUSD",
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Return the current market regime, measured from the platform's own spot bars.

    Every figure that was not measured is ``None``, with ``reason`` saying why,
    and ``data_source`` is ``"unavailable"``. It used to fetch yfinance ``GC=F``
    (futures, not spot) and, when that failed, return its starting defaults
    (ranging / 0.5 / medium / neutral) as if they had been measured.
    """
    symbol = symbol or "XAUUSD"
    symbol_norm = symbol.replace("/", "").replace("%2F", "").replace("_", "").upper()

    bars, bar_source, reason, bar_timeframe = await _regime_bars(symbol_norm, user)
    closes = [float(b["close"]) for b in bars]
    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    last_ts = _bar_epoch(bars[-1].get("timestamp")) if bars else None
    as_of = datetime.fromtimestamp(last_ts, tz=timezone.utc).isoformat() if last_ts is not None else None

    if reason is not None:
        pass  # _regime_bars already said why these bars are not the current market
    elif bars and len(closes) < _REGIME_MIN_BARS:
        reason = f"Only {len(closes)} spot bars for {symbol_norm}; the regime needs at least {_REGIME_MIN_BARS}."
    elif bars and last_ts is None:
        reason = f"The spot bars for {symbol_norm} carry no usable timestamp, so their age is unknown."
    elif bars and time.time() - last_ts > _REGIME_STALE_AFTER_S:
        age_days = (time.time() - last_ts) / 86400
        reason = (
            f"The newest spot bar for {symbol_norm} is {age_days:.0f} days old (as of {as_of}, source "
            f"{bar_source}); a past market's regime is not the current one."
        )

    measured = reason is None and len(closes) >= _REGIME_MIN_BARS
    regime: str | None = None
    confidence: float | None = None
    volatility: str | None = None
    trend: str | None = None
    description: str | None = None

    if measured:
        ema20 = _ema(closes[-20:], 0.1)
        ema50 = _ema(closes[-min(50, len(closes)) :], 0.04)
        ema_spread = (ema20 - ema50) / ema50 if ema50 > 0 else 0
        price_vs_ema20 = (closes[-1] - ema20) / ema20 if ema20 > 0 else 0

        trs = [
            max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
            for i in range(len(closes) - 14, len(closes))
        ]
        atr = sum(trs) / len(trs)
        atr_pct = atr / closes[-1] if closes[-1] > 0 else 0
        volatility = "high" if atr_pct > 0.015 else "low" if atr_pct < 0.005 else "medium"

        if ema_spread > 0.005 and price_vs_ema20 > 0.002:
            regime, trend = "trending_up", "bullish"
            confidence = min(0.90, 0.55 + abs(ema_spread) * 15)
            description = f"Bullish trend: EMA20 ({ema20:.2f}) > EMA50 ({ema50:.2f}), price above EMA20"
        elif ema_spread < -0.005 and price_vs_ema20 < -0.002:
            regime, trend = "trending_down", "bearish"
            confidence = min(0.90, 0.55 + abs(ema_spread) * 15)
            description = f"Bearish trend: EMA20 ({ema20:.2f}) < EMA50 ({ema50:.2f}), price below EMA20"
        else:
            regime, trend = "ranging", "neutral"
            confidence = 0.65
            description = f"Ranging market: EMA spread {ema_spread * 100:.2f}%, ATR {atr_pct * 100:.2f}%"

    # The regime router, when it has classified something, is its own measurement
    # of the regime. It says nothing about volatility or trend, so those stay as
    # measured above (or None).
    try:
        from core.app_state import app_state as _as

        rr = getattr(_as, "regime_router", None)
        if rr is not None:
            status_dict = rr.status()
            if status_dict.get("current_regime", "unknown") != "unknown":
                return {
                    **status_dict,
                    "regime": status_dict.get("current_regime"),
                    "confidence": status_dict.get("confidence"),
                    "volatility": volatility,
                    "trend": trend,
                    "description": description,
                    "data_source": "regime_router",
                    "bars_analyzed": len(closes) if measured else 0,
                    "as_of": as_of,
                    "timeframe": bar_timeframe if measured else None,
                    "reason": reason,
                }
    except Exception:  # nosec B110  # noqa: S110
        pass

    return {
        "regime": regime,
        "current_regime": regime,
        "confidence": round(confidence, 3) if confidence is not None else None,
        "volatility": volatility,
        "trend": trend,
        "description": description,
        "selected_strategy": (
            None if regime is None else "TrendFollowing" if "trending" in regime else "MeanReversion"
        ),
        "manifest_entries": {},
        "data_source": bar_source if measured else "unavailable",
        "bars_analyzed": len(closes) if measured else 0,
        "as_of": as_of,
        "timeframe": bar_timeframe if measured else None,
        "reason": reason,
    }


@router.get("/regime/history", response_model=None, summary="Recent regime transition history")
async def get_regime_history(
    limit: int = 20,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Return the last N regime transitions with timestamps. Requires: any authenticated user."""
    try:
        from core.app_state import app_state

        regime_router = getattr(app_state, "regime_router", None)
        if regime_router is None:
            return {"history": []}
        return {"history": regime_router.regime_history(limit=limit)}
    except Exception as exc:
        logger.warning("get_regime_history failed: %s", exc)
        return {"history": [], "error": "Regime history unavailable — check server logs"}


# ── Stress test endpoint ──────────────────────────────────────────────────────


@router.get(
    "/stress-test",
    response_model=None,
    summary="Run historical stress scenarios on current position",
)
async def run_stress_test(
    position_value: float = 10000.0,
    equity: float = 100000.0,
    leverage: float = 1.0,
    max_loss_pct: float = 0.20,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Apply historical and hypothetical stress scenarios to a position.

    Requires: any authenticated user.

    Returns scenario-by-scenario P&L impact and a gate pass/fail result.
    Scenarios include COVID crash (-12.5%), 2022 rate shock (-20%),
    2013 taper tantrum (-28%), GFC 2008 (-30%), and others.

    Parameters
    ----------
    position_value : Current position size in USD.
    equity         : Total account equity in USD (used for gate check).
    leverage       : Leverage multiplier (1.0 = no leverage).
    max_loss_pct   : Gate threshold — any scenario exceeding this fraction
                     of equity marks gate_passed=False.
    """
    _logger = logger
    try:
        from risk.stress_test import run_all_scenarios

        return run_all_scenarios(
            position_value=position_value,
            equity=equity,
            leverage=leverage,
            max_loss_pct=max_loss_pct,
        )
    except Exception:
        _logger.exception("Stress test failed")
        raise HTTPException(status_code=500, detail="Stress test failed — check server logs") from None


# ── Chart-bot endpoints ───────────────────────────────────────────────────────
# These endpoints are called by frontend/src/features/chart-bot/services/chart-api.ts
# and provide technical analysis data for the interactive chart overlay.


def _ohlcv_to_df(ohlcv_list: list[Any]) -> Any | None:
    """Convert a list of OHLCV namedtuples/dicts to a pandas DataFrame."""
    try:
        import pandas as pd

        if not ohlcv_list:
            return None
        rows = []
        for bar in ohlcv_list:
            if hasattr(bar, "_asdict"):
                rows.append(bar._asdict())
            elif hasattr(bar, "__dict__"):
                rows.append(bar.__dict__)
            else:
                rows.append(dict(bar))
        df = pd.DataFrame(rows)
        # Normalise column names to lowercase
        df.columns = [c.lower() for c in df.columns]
        return df
    except Exception as exc:
        logger.debug("_ohlcv_to_df failed: %s", exc)
        return None


def _bars_are_usable(bars: Any) -> bool:
    """True when `bars` carry enough varying closes to be worth analysing.

    Mirrors the guardrail `/ohlcv` applies to price-engine output: at least two
    bars, with some movement between them. A flat run is the paper engine's
    placeholder, and handing it to the pattern/level detectors yields
    confident-looking output derived from data that says nothing — so it is
    treated as a miss, letting the yfinance/CSV fallbacks take their turn.

    Accepts both the attribute-style bars the price engine yields and the
    dict-style bars the fallbacks build. Bars with no readable close are
    unusable too: `_ohlcv_to_df` consumers index `df["close"]` directly.
    """
    if not bars or len(bars) < 2:
        return False
    closes: list[float] = []
    for bar in bars:
        value = bar.get("close") if isinstance(bar, dict) else getattr(bar, "close", None)
        try:
            closes.append(float(value))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False
    return max(closes) - min(closes) > 0.0


# Total wall-clock budget for one _get_ohlcv_for_symbol call, shared across
# every fallback leg.
#
# The legs used to carry independent 25s and 20s timeouts, which sum to 45s. That
# is a genuine hazard on its own: one request could pin a worker for 45 seconds
# while upstreams were degraded, and 45s is also exactly the runtime invariant
# checker's HTTP_TIMEOUT.
#
# Note what this does NOT claim. Bounding the fetch did not stop
# /api/trading/patterns timing out in CI — it still does, so that probe has a
# cause upstream of this function that is still being tracked down. What this
# does guarantee is that the fetch itself can no longer be the one responsible:
# each leg gets whatever is left of the budget, and a leg is skipped outright
# once nothing is left, so the total is bounded however many sources are tried.
#
# The bundled gold CSV at the end of the chain is local, but it only answers
# daily/weekly timeframes (_load_gold_history_csv returns [] for intraday), so
# it is not a universal backstop — on a 1h request the chain really can come
# back empty.


def _ohlcv_budget_from_env(raw: str | None, default: float = 20.0) -> float:
    """Parse OHLCV_FETCH_BUDGET_S, falling back rather than killing the import.

    This is evaluated at module import, so a bare ``float(os.getenv(...))`` turns
    a typo'd env var into a ValueError that stops ``api.trading`` — and therefore
    every trading route — from loading at all. A misconfigured tuning knob must
    not be able to take the API down, so an unusable value logs and falls back.
    Non-positive values are rejected too: a zero or negative budget would skip
    every leg and silently return no data.
    """
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("OHLCV_FETCH_BUDGET_S=%r is not a number — using %.0fs", raw, default)
        return default
    if value <= 0:
        logger.warning("OHLCV_FETCH_BUDGET_S=%r must be > 0 — using %.0fs", raw, default)
        return default
    return value


# The literal default is passed inline as well as being the function's
# fallback: Gate B reads os.getenv() calls statically and treats a var with
# no inline default as one the compose file is required to forward.
_OHLCV_TOTAL_BUDGET_S = _ohlcv_budget_from_env(os.getenv("OHLCV_FETCH_BUDGET_S", "20"))
_OHLCV_ENGINE_TIMEOUT_S = 25.0
_OHLCV_YFINANCE_TIMEOUT_S = 20.0
# Below this there is no point starting a network leg — it cannot finish, and
# trying only delays the local fallback.
_OHLCV_MIN_LEG_S = 1.0


def _ohlcv_leg_timeout(deadline: float, leg_cap: float) -> float | None:
    """Seconds this leg may use, or None when the shared budget is spent.

    None means "skip this leg": fall through to the next source rather than
    starting a request there is no time left to finish.
    """
    remaining = deadline - time.monotonic()
    if remaining < _OHLCV_MIN_LEG_S:
        return None
    return min(leg_cap, remaining)


async def _get_ohlcv_for_symbol(symbol: str, timeframe: str = "1h", limit: int = 200) -> list:
    """Fetch OHLCV bars for a symbol: price engine, then yfinance, then gold CSV.

    Used by /patterns and /levels. This previously asked the price engine and
    nothing else, returning [] on any miss — so both endpoints reported "no
    patterns" / "no levels" whenever the engine simply had no data for that
    symbol, which is a very different statement. /ohlcv already had the full
    fallback chain; these two never used it.

    Note the symbol form. Callers arrive via `_normalise_symbol` (OANDA style,
    `XAU_USD`) while `_yf_ticker_map` is keyed on the compact form used in
    config/multi_source_feed.yaml (`XAUUSD`), so the ticker lookup is done on
    the compact spelling. Passing the OANDA form straight through would miss
    every entry and silently disable the fallback again.

    The price-engine call carries the same usability check `/ohlcv` applies, so
    placeholder bars do not suppress the fallbacks.

    Every leg draws from one shared `_OHLCV_TOTAL_BUDGET_S` deadline, so the
    whole call is bounded no matter how many sources it has to try.
    """
    deadline = time.monotonic() + _OHLCV_TOTAL_BUDGET_S
    try:
        from core.app_state import app_state

        leg = _ohlcv_leg_timeout(deadline, _OHLCV_ENGINE_TIMEOUT_S)
        if app_state and app_state.price_engine and leg is not None:
            engine_get = app_state.price_engine.get_ohlcv
            if asyncio.iscoroutinefunction(engine_get):
                bars = await asyncio.wait_for(engine_get(symbol, timeframe, limit), timeout=leg)
            else:
                # A *synchronous* get_ohlcv cannot be passed to wait_for: calling
                # it runs the blocking work inline on the event loop first — for
                # however long it takes, with the timeout doing nothing — and
                # wait_for then raises TypeError on the returned list, so the
                # result is discarded and the price engine is silently skipped.
                # data_layer.orchestrator.get_ohlcv is exactly this shape, so the
                # bug is one swapped engine away. Run it off-loop and bounded.
                _loop = asyncio.get_running_loop()
                bars = await asyncio.wait_for(
                    _loop.run_in_executor(None, engine_get, symbol, timeframe, limit),
                    timeout=leg,
                )
            if _bars_are_usable(bars):
                return bars
            logger.debug(
                "Price engine returned %d unusable bar(s) for %s — trying yfinance",
                len(bars or []),
                symbol,
            )
    except TimeoutError:
        logger.warning("Price engine OHLCV timed out for %s — falling back to yfinance", symbol)
    except Exception as exc:
        logger.debug("Price engine OHLCV fetch failed for %s: %s", symbol, exc)

    compact = symbol.replace("/", "").replace("_", "").upper()

    # Bundled approved history before yfinance — same rule as /ohlcv.
    bundled_bars = _bundled_history_bars(compact, timeframe, limit)
    if bundled_bars:
        return bundled_bars

    # yfinance — same ticker table and "" == no Yahoo source convention as /ohlcv.
    ticker_sym = _yf_ticker_map().get(compact, compact)
    yf_leg = _ohlcv_leg_timeout(deadline, _OHLCV_YFINANCE_TIMEOUT_S)
    if ticker_sym and yf_leg is None:
        logger.debug("OHLCV budget spent before yfinance for %s — using local sources only", compact)
    if ticker_sym and yf_leg is not None:
        try:
            _yf = importlib.import_module("yfinance")

            interval, period = {
                "1m": ("1m", "7d"),
                "5m": ("5m", "60d"),
                "15m": ("15m", "60d"),
                "30m": ("30m", "60d"),
                "1h": ("1h", "60d"),
                "4h": ("1h", "60d"),
                "1d": ("1d", "max"),
                "1w": ("1wk", "max"),
            }.get(timeframe, ("1h", "60d"))

            def _fetch() -> list:
                df = _yf.Ticker(ticker_sym).history(period=period, interval=interval, auto_adjust=True)
                if df.empty:
                    return []
                if timeframe == "4h":
                    df = (
                        df.resample("4h")
                        .agg(
                            {
                                "Open": "first",
                                "High": "max",
                                "Low": "min",
                                "Close": "last",
                                "Volume": "sum",
                            }
                        )
                        .dropna(subset=["Open", "Close"])
                    )
                return [
                    {
                        "timestamp": int(ts.timestamp()),
                        "open": round(float(row["Open"]), 5),
                        "high": round(float(row["High"]), 5),
                        "low": round(float(row["Low"]), 5),
                        "close": round(float(row["Close"]), 5),
                        "volume": round(float(row.get("Volume", 0)), 2),
                    }
                    for ts, row in df.tail(limit).iterrows()
                ]

            loop = asyncio.get_running_loop()
            bars = await asyncio.wait_for(loop.run_in_executor(None, _fetch), timeout=yf_leg)
            if bars:
                return bars
        except Exception as exc:
            logger.debug("yfinance OHLCV fallback failed for %s: %s", compact, exc)

    # Bundled deep-history gold CSV — the last real source, as in /ohlcv.
    if compact == "XAUUSD":
        csv_bars = _load_gold_history_csv(timeframe, limit)
        if csv_bars:
            return csv_bars

    return []


def _normalise_symbol(symbol: str) -> str:
    """Convert any symbol variant to OANDA/price-engine form (XAU_USD).

    Delegates to utils.symbol.to_oanda so all normalisation logic lives
    in one place.  Kept as a module-level function for backward compat.
    """
    from utils.symbol import to_oanda

    return to_oanda(symbol)


@router.get("/levels", response_model=None, summary="Support and resistance levels for a symbol")
async def get_levels(
    symbol: str = Query(..., description="Trading symbol, e.g. XAU/USD"),
    timeframe: str = Query("1h", description="OHLCV timeframe"),
    limit: int = Query(200, ge=20, le=1000),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Detect support and resistance levels using swing-high/low analysis.

    Returns levels grouped by type (support, resistance, pivot) with
    strength scores and touch counts.
    """
    norm = _normalise_symbol(symbol)
    ohlcv = await _get_ohlcv_for_symbol(norm, timeframe, limit)
    df = _ohlcv_to_df(ohlcv)

    if df is None or df.empty:
        return {"levels": [], "symbol": symbol, "note": "Insufficient OHLCV data"}

    try:
        from analysis.patterns.support_resistance import SupportResistanceDetector

        detector = SupportResistanceDetector()
        current_price = float(df["close"].iloc[-1]) if "close" in df.columns else None
        result = detector.detect_levels(df, current_price=current_price)

        levels = []
        for level_type, level_list in result.items():
            for lvl in level_list:
                entry = {
                    "type": level_type,
                    "price": float(getattr(lvl, "price", 0)),
                    "strength": float(getattr(lvl, "strength", 0)),
                    "touches": int(getattr(lvl, "touches", 0)),
                    "label": getattr(lvl, "label", level_type),
                }
                levels.append(entry)

        levels.sort(key=lambda x: x["strength"], reverse=True)
        return {"levels": levels, "symbol": symbol, "count": len(levels)}
    except Exception as exc:
        logger.warning("Support/resistance detection failed for %s: %s", symbol, exc)
        return {"levels": [], "symbol": symbol, "error": "Detection unavailable"}


def _df_timestamps_seconds(df: Any) -> list[float] | None:
    """Extract per-bar unix-second timestamps from an OHLCV DataFrame.

    Handles a `time`/`timestamp`/`date` column in seconds, milliseconds, or
    pandas datetime form. Returns None if no usable time column exists.
    """
    try:
        import pandas as pd

        col = next((c for c in ("time", "timestamp", "date", "datetime") if c in df.columns), None)
        if col is None:
            return None
        series = df[col]
        if pd.api.types.is_datetime64_any_dtype(series):
            return [ts.timestamp() for ts in pd.to_datetime(series)]
        out: list[float] = []
        for v in series.tolist():
            f = float(v)
            out.append(f / 1000.0 if f > 1e10 else f)  # ms → s
        return out
    except Exception:  # nosec B110 — best-effort time extraction; caller falls back
        return None


def _build_trendlines_from_df(df: Any) -> list[dict[str, Any]]:
    """Fit upper (resistance) and lower (support) trendlines through recent
    swing highs/lows and return them as chart-overlay ``TrendLine`` objects.

    Output matches the frontend ``TrendLine`` shape (startTime/startPrice/
    endTime/endPrice/type/strength/aiGenerated) so the chart can draw them
    directly.
    """
    from analysis.patterns.chart_patterns import _find_peaks, _find_troughs, _linear_fit

    cols = {c.lower(): c for c in df.columns}
    if "high" not in cols or "low" not in cols or "close" not in cols:
        return []

    highs = df[cols["high"]].astype(float).tolist()
    lows = df[cols["low"]].astype(float).tolist()
    n = len(highs)
    if n < 20:
        return []

    times = _df_timestamps_seconds(df) or [float(i) for i in range(n)]
    scale = sum(highs) / n
    flat = scale * 4e-3  # < ~0.4% total drift ⇒ horizontal

    def line(name: str, indices: list[int], values: list[float]) -> dict | None:
        # Use the most recent swings so the line reflects the current channel.
        pts = indices[-6:]
        if len(pts) < 2:
            return None
        xs = [float(i) for i in pts]
        ys = [values[i] for i in pts]
        slope, intercept, r2 = _linear_fit(xs, ys)
        x0, x1 = pts[0], pts[-1]
        start_price = slope * x0 + intercept
        end_price = slope * x1 + intercept
        disp = end_price - start_price
        kind = "uptrend" if disp > flat else "downtrend" if disp < -flat else "horizontal"
        return {
            "id": name,
            "startTime": times[x0],
            "startPrice": round(start_price, 5),
            "endTime": times[x1],
            "endPrice": round(end_price, 5),
            "type": kind,
            "strength": round(r2, 4),
            "aiGenerated": True,
        }

    out: list[dict] = []
    resistance = line("resistance", _find_peaks(highs, 3), highs)
    support = line("support", _find_troughs(lows, 3), lows)
    if resistance:
        out.append(resistance)
    if support:
        out.append(support)
    return out


@router.get("/trendlines", response_model=None, summary="Trendlines for a symbol")
async def get_trendlines(
    symbol: str = Query(..., description="Trading symbol, e.g. XAU/USD"),
    timeframe: str = Query("1h", description="OHLCV timeframe"),
    limit: int = Query(200, ge=20, le=1000),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Detect support/resistance trendlines from OHLCV data.

    Fits an upper line through recent swing highs and a lower line through
    recent swing lows and returns them as chart-overlay ``TrendLine`` objects
    (startTime/startPrice/endTime/endPrice/type/strength).
    """
    norm = _normalise_symbol(symbol)
    ohlcv = await _get_ohlcv_for_symbol(norm, timeframe, limit)
    df = _ohlcv_to_df(ohlcv)

    if df is None or df.empty:
        return {"trendlines": [], "symbol": symbol, "note": "Insufficient OHLCV data"}

    try:
        trendlines = _build_trendlines_from_df(df)
        return {"trendlines": trendlines, "symbol": symbol, "count": len(trendlines)}
    except Exception as exc:
        logger.warning("Trendline detection failed for %s: %s", symbol, exc)
        return {"trendlines": [], "symbol": symbol, "error": "Detection unavailable"}


@router.get("/patterns", response_model=None, summary="Chart patterns for a symbol")
async def get_chart_patterns(
    symbol: str = Query(..., description="Trading symbol, e.g. XAU/USD"),
    timeframe: str = Query("1h", description="OHLCV timeframe"),
    limit: int = Query(200, ge=20, le=1000),
    min_confidence: float = Query(0.5, ge=0.0, le=1.0),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Detect chart patterns for a symbol.

    Combines two engines so the result covers both classic reversal patterns
    and the broader continuation/harmonic families:
      * ChartPatternDetector  — head & shoulders, double top/bottom, triangles
      * AdvancedPatternDetector — wedges, flags, pennants, rectangles, harmonics,
        support/resistance

    Returns patterns sorted by confidence descending, de-duplicated across both
    engines, each with entry/target/stop price levels.
    """
    norm = _normalise_symbol(symbol)
    # The runtime invariant checker reports this endpoint as "timed out" at its
    # 45s HTTP_TIMEOUT, and bounding the fetch did not stop it — so log how long
    # the fetch actually took. Without this the next failure is as opaque as the
    # last one.
    _t0 = time.perf_counter()
    ohlcv = await _get_ohlcv_for_symbol(norm, timeframe, limit)
    _fetch_s = time.perf_counter() - _t0
    if _fetch_s > 5.0:
        logger.warning(
            "/patterns OHLCV fetch took %.1fs for %s %s (limit=%s, budget=%.0fs) — %d bars",
            _fetch_s,
            norm,
            timeframe,
            limit,
            _OHLCV_TOTAL_BUDGET_S,
            len(ohlcv or []),
        )
    df = _ohlcv_to_df(ohlcv)

    if df is None or df.empty:
        return {
            "patterns": [],
            "symbol": symbol,
            "count": 0,
            "note": (
                "No OHLCV data available for this symbol/timeframe yet. Pattern "
                "detection needs at least ~20 bars of history."
            ),
        }
    if len(df) < 20:
        return {
            "patterns": [],
            "symbol": symbol,
            "count": 0,
            "bars": int(len(df)),
            "note": (
                f"Only {len(df)} bars available; need at least 20 to detect patterns. Try a longer/lower timeframe."
            ),
        }

    # Use the last close as the entry fallback for patterns whose geometry does
    # not pin a precise breakout level (e.g. symmetrical triangles).
    try:
        last_close = float(df[[c for c in df.columns if c.lower() == "close"][0]].iloc[-1])
    except Exception:
        last_close = 0.0

    patterns: list[dict] = []

    # Canonical pattern names. The two engines name the same pattern differently
    # (classic: "head_and_shoulders", "bull_flag"; advanced enum: "head_shoulders",
    # "flag"), which defeated the cross-engine de-dup below and showed the SAME
    # pattern twice. Normalise both to one vocabulary so duplicates collapse.
    _PATTERN_ALIASES = {
        "head_and_shoulders": "head_shoulders",
        "inverse_head_and_shoulders": "inverse_head_shoulders",
        "bull_flag": "flag",
        "bear_flag": "flag",
        "bull_pennant": "pennant",
        "bear_pennant": "pennant",
    }

    def _canon(t: str) -> str:
        return _PATTERN_ALIASES.get(t, t)

    # ── Engine 1: classic reversal/continuation patterns ──────────────────────
    try:
        from analysis.patterns.chart_patterns import ChartPatternDetector

        for p in ChartPatternDetector().detect_patterns(df, min_confidence=min_confidence):
            entry = float(getattr(p, "entry_price", 0) or 0) or last_close
            patterns.append(
                {
                    "pattern_type": _canon(str(getattr(p, "pattern_type", ""))),
                    "direction": str(getattr(p, "direction", "neutral")),
                    "confidence": float(getattr(p, "confidence", 0)),
                    "entry_price": entry,
                    "target_price": float(getattr(p, "target_price", 0) or 0),
                    "stop_loss": float(getattr(p, "stop_loss", 0) or 0),
                    "start_index": int(getattr(p, "start_index", 0)),
                    "end_index": int(getattr(p, "end_index", 0)),
                    "description": str(getattr(p, "description", "")),
                    "source": "classic",
                }
            )
    except Exception as exc:
        logger.warning("Classic pattern detection failed for %s: %s", symbol, exc)

    # ── Engine 2: advanced families (wedges, flags, harmonics, S/R) ───────────
    try:
        from analysis.patterns.advanced_patterns import AdvancedPatternDetector

        for advanced_pattern in AdvancedPatternDetector().detect_all_patterns(df, min_confidence=min_confidence):
            patterns.append(
                {
                    "pattern_type": _canon(str(getattr(getattr(advanced_pattern, "pattern_type", ""), "value", ""))),
                    "direction": str(getattr(getattr(advanced_pattern, "direction", ""), "value", "neutral")),
                    "confidence": float(getattr(advanced_pattern, "confidence", 0)),
                    "entry_price": float(getattr(advanced_pattern, "entry_price", 0) or 0) or last_close,
                    "target_price": float(getattr(advanced_pattern, "target_price", 0) or 0),
                    "stop_loss": float(getattr(advanced_pattern, "stop_loss", 0) or 0),
                    "start_index": int(getattr(advanced_pattern, "pattern_start_idx", 0)),
                    "end_index": int(getattr(advanced_pattern, "pattern_end_idx", 0)),
                    "description": f"{str(getattr(getattr(advanced_pattern, 'pattern_type', ''), 'value', '')).replace('_', ' ').title()} pattern",
                    "source": "advanced",
                }
            )
    except Exception as exc:
        logger.warning("Advanced pattern detection failed for %s: %s", symbol, exc)

    # Collapse duplicates into distinct patterns. The detectors emit one signal
    # per sliding window, so a single flat zone produces dozens of overlapping/
    # adjacent same-type detections (e.g. 18 identical "rectangle bearish 0.71"
    # tiles). Merge any same-type + same-direction detections whose ranges
    # overlap OR sit within a small gap into ONE pattern spanning the whole
    # region, keeping the highest-confidence detection's levels. This yields one
    # pattern per real formation instead of the same pattern repeated.
    _ADJ_GAP = 3  # bars; tiled detections sit ~1 bar apart, distinct ones far more
    patterns.sort(key=lambda d: (d["pattern_type"], d["direction"], d["start_index"]))
    merged: list[dict] = []
    for cand in patterns:
        host = next(
            (
                k
                for k in merged
                if k["pattern_type"] == cand["pattern_type"]
                and k["direction"] == cand["direction"]
                and cand["start_index"] <= k["end_index"] + _ADJ_GAP
            ),
            None,
        )
        if host is None:
            merged.append(dict(cand))
            continue
        # Extend the region; adopt the stronger detection's confidence + levels.
        host["end_index"] = max(host["end_index"], cand["end_index"])
        if cand["confidence"] > host["confidence"]:
            for _k in (
                "confidence",
                "entry_price",
                "target_price",
                "stop_loss",
                "description",
                "source",
            ):
                host[_k] = cand[_k]

    merged.sort(key=lambda d: d["confidence"], reverse=True)
    return {"patterns": merged, "symbol": symbol, "count": len(merged), "bars": int(len(df))}


@router.get("/equity-curve", response_model=None, summary="Equity curve data points")
async def get_equity_curve_alias(
    days: int = Query(90, ge=1, le=365),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Return equity curve data points for the given number of days.

    Returns the authenticated account curve for the chart-bot frontend.
    """
    try:
        from api.performance import account_equity_curve

        return await account_equity_curve(user=user)
    except Exception as exc:
        logger.warning("equity-curve alias failed: %s", exc)
        raise HTTPException(status_code=503, detail="Account equity curve unavailable") from exc


@router.get("/microstructure", response_model=None, summary="Market microstructure snapshot")
async def get_microstructure_alias(
    symbol: str = Query(..., description="Trading symbol, e.g. XAU/USD"),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Return market microstructure data (spread, order flow, VWAP) for a symbol.

    Delegates to the data-layer microstructure endpoint when available.
    """
    try:
        from data_layer.orchestrator import orchestrator as _data_layer

        summary = _data_layer.get_microstructure_summary()
        if summary is not None:
            return summary
    except Exception:  # nosec B110  # noqa: S110
        # Data-layer microstructure unavailable; build from tick data below.
        pass

    # Fallback: build from price engine tick data
    try:
        from core.app_state import app_state

        if app_state and app_state.price_engine:
            norm = _normalise_symbol(symbol)
            tick = (
                app_state.price_engine.get_latest_tick(norm)
                if hasattr(app_state.price_engine, "get_latest_tick")
                else None
            )
            if tick:
                spread = float(getattr(tick, "ask", 0) - getattr(tick, "bid", 0))
                mid = (float(getattr(tick, "ask", 0)) + float(getattr(tick, "bid", 0))) / 2
                return {
                    "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                    "spread": spread,
                    "spreadPct": spread / mid if mid else 0,
                    "bidDepth": 0,
                    "askDepth": 0,
                    "orderFlowImbalance": 0,
                    "tradePressure": 50,
                    "tickDirection": "flat",
                    "vwap": mid,
                    "twap": mid,
                    "marketImpact": 0,
                }
    except Exception as exc:
        logger.debug("Microstructure fallback failed: %s", exc)

    return {
        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
        "spread": 0,
        "spreadPct": 0,
        "bidDepth": 0,
        "askDepth": 0,
        "orderFlowImbalance": 0,
        "tradePressure": 50,
        "tickDirection": "flat",
        "vwap": 0,
        "twap": 0,
        "marketImpact": 0,
    }


_register_mobile_order_handler()
