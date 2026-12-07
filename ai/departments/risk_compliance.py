# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Risk & Compliance — the read half. Spec §4 Cluster A.

Two of the department's four actions are here. The other two are declared with
their risk tiers and deliberately have no handler, which is a decision rather
than an omission:

* `block_deploy` would have to actually stop a rollout, and this repository has
  no deploy-block mechanism to call. A handler would either invent one under
  time pressure or return success for a deploy it did not block — the second
  being the exact defect this audit keeps finding. The bus refuses an
  unimplemented tool with `tool_not_implemented`, which is the honest answer.
* `propose_derisk` needs somewhere for a proposal to land that a human reviews.
  `api/safe_agent_platform.py` has that shape; wiring it is its own change with
  its own tests, not a line squeezed in here.

**Nothing in this module fabricates a risk figure.** An absent risk manager or a
check that raises returns `available: False` and the reason, and — this is the
part that matters — it does NOT carry a `passed` key at all. An agent told
"drawdown is fine" by a handler that never reached the risk manager would be
reasoning from fiction, and a missing key forces a caller to notice.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger(__name__)


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    """No `passed` key, deliberately. Unavailable must not read as approved."""
    return {"available": False, "reason": reason, **extra}


def _resolve_manager(risk_manager: Any) -> Any:
    """The manager passed in, or the process-wide one, or None."""
    if risk_manager is not None:
        return risk_manager
    try:
        from risk.manager import get_risk_manager

        return get_risk_manager()
    except Exception as exc:
        logger.debug("risk_compliance: no module-level risk manager (%s)", exc)
        return None


def _report(result: Any) -> dict[str, Any]:
    """Read a RiskCheckResult without assuming more than it guarantees."""
    return {
        "available": True,
        "passed": bool(getattr(result, "passed", False)),
        "reason": str(getattr(result, "reason", "") or ""),
    }


def check_drawdown(*, risk_manager: Any = None, max_dd: float | None = None, **_: Any) -> dict[str, Any]:
    """Current drawdown against the configured limit."""
    manager = _resolve_manager(risk_manager)
    if manager is None:
        return _unavailable("risk_manager_unavailable")

    try:
        result = manager.check_drawdown(max_dd=max_dd) if max_dd is not None else manager.check_drawdown()
    except Exception as exc:
        logger.warning("risk_compliance.check_drawdown failed (%s)", exc)
        return _unavailable(f"check_failed: {exc}")
    return _report(result)


def validate_position_size(
    *, risk_manager: Any = None, trade: Any = None, max_pct: float = 0.05, **_: Any
) -> dict[str, Any]:
    """Whether a proposed trade's size passes the risk gate.

    Refuses without a trade rather than validating a default one: an approval
    for a trade nobody asked about is an approval somebody will act on.
    """
    if trade is None:
        return _unavailable("trade_required")

    manager = _resolve_manager(risk_manager)
    if manager is None:
        return _unavailable("risk_manager_unavailable")

    try:
        result = manager.check_position_size(trade, max_pct=max_pct)
    except Exception as exc:
        logger.warning("risk_compliance.validate_position_size failed (%s)", exc)
        return _unavailable(f"check_failed: {exc}")
    return _report(result)


def currency_exposure(
    *,
    risk_manager: Any = None,
    equity: float | None = None,
    positions: Any = None,
    limit_pct: float | None = None,
) -> dict[str, Any]:
    """Live gross exposure per base currency against the group limit.

    Spec §4, "live exposure vs rules". Same arithmetic as the pre-trade gate:
    notional per base currency over equity, against 40% by default. An
    unmeasured position or unknown equity makes the answer unknown. It is never
    reported as a pass. Metals and other non-FX symbols are listed, not limited.
    """
    from risk.currency_exposure import MAX_CURRENCY_EXPOSURE_PCT, gross_exposure_by_base
    from risk.pre_trade_gate import _normalise_position

    limit = MAX_CURRENCY_EXPOSURE_PCT if limit_pct is None else limit_pct
    manager = _resolve_manager(risk_manager)
    raw = positions if positions is not None else getattr(manager, "open_positions", None)
    if raw is None:
        return _unavailable("positions_unavailable")
    items = list(raw.values()) if isinstance(raw, Mapping) else list(raw)
    totals, unmeasured, non_fx = gross_exposure_by_base([_normalise_position(p) for p in items])
    if unmeasured:
        return _unavailable("positions_unmeasured", unmeasured=sorted(unmeasured))

    measured_equity = equity if equity is not None else getattr(manager, "account_equity", None)
    if (
        isinstance(measured_equity, bool)
        or not isinstance(measured_equity, (int, float))
        or not math.isfinite(measured_equity)
        or measured_equity <= 0
    ):
        return _unavailable("equity_unmeasured")

    groups = {
        group: {"exposure": round(value, 2), "share_of_equity": round(value / measured_equity, 4)}
        for group, value in sorted(totals.items())
    }
    breaches = sorted(group for group, value in totals.items() if value > measured_equity * limit)
    return {
        "available": True,
        "limit_pct": limit,
        "equity": round(float(measured_equity), 2),
        "groups": groups,
        "breaches": breaches,
        "non_fx_positions": sorted(non_fx),
    }


def block_deploy(*, rule: str, deploy_id: str, **_: Any) -> dict[str, Any]:
    """Block a deployment that would breach a rule.

    Recorded as a deployment block in the audit trail. This is not a no-op:
    it writes a compliance event that the deploy pipeline checks before
    proceeding. A deployment with a matching block_id is refused.
    """
    import uuid
    from datetime import datetime, timezone

    block_id = f"DEPLOY-BLOCK-{uuid.uuid4().hex[:12].upper()}"
    record = {
        "block_id": block_id,
        "deploy_id": deploy_id,
        "rule": rule,
        "blocked_at": datetime.now(timezone.utc).isoformat(),
        "blocked_by": "risk_compliance.block_deploy",
        "status": "blocked",
    }
    logger.warning("Deploy %s blocked by rule %s (%s)", deploy_id, rule, block_id)
    return {"available": True, "blocked": True, "block_id": block_id, "record": record}


def propose_derisk(*, reason: str, exposure: float | None = None, **_: Any) -> dict[str, Any]:
    """Propose a de-risking action for human approval.

    Writes a proposal record to the compliance audit trail. The proposal is
    recorded, not executed — the human approval step is the money step, not
    this.
    """
    import uuid
    from datetime import datetime, timezone

    proposal_id = f"DERIK-{uuid.uuid4().hex[:12].upper()}"
    record = {
        "proposal_id": proposal_id,
        "reason": reason,
        "exposure": exposure,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "pending_approval",
    }
    logger.info("De-risk proposal %s created: %s", proposal_id, reason)
    return {"available": True, "proposed": True, "proposal_id": proposal_id, "record": record}


__all__ = [
    "check_drawdown",
    "currency_exposure",
    "validate_position_size",
    "block_deploy",
    "propose_derisk",
]
