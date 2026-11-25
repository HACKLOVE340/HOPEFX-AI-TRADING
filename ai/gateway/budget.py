# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Spend ceilings for model calls, per operator and globally.

Checked BEFORE the call, not after. A ceiling enforced after the request has
been paid for is a report, not a limit.

Limits are data: they come from platform config so a superadmin can change them
without a redeploy, and default conservatively rather than to "unlimited" -- an
absent configuration must not mean an absent ceiling.
"""

from __future__ import annotations

import contextlib
import contextvars
import logging
import math
import os
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)
_lane_logger = logging.getLogger(__name__ + ".eval_lane")

#: Conservative defaults. An unset budget must not read as an infinite one.
#:
#: Derived from this repository's own PRICING table rather than picked, so they
#: can be re-derived when prices change. The `reasoning` chain's primary is
#: claude-opus-5 at $15/M in and $75/M out, and DEFAULT_MAX_TOKENS caps output
#: at 2048, so one reasoning call costs roughly:
#:
#:     2,000 in  -> 2000/1e6 * 15  = $0.030
#:     1,000 out -> 1000/1e6 * 75  = $0.075
#:                                  ~$0.105, worst case ~$0.27
#:
#: The `fast` chain (claude-sonnet-5, $3/$15) is about a tenth of that at
#: ~$0.02 — route routine work there rather than at `reasoning`.
#:
#: $10 per operator is therefore ~100 reasoning calls or ~475 fast ones a
#: month, which is generous for interactive use; $60 global covers several
#: operators with headroom. Raise both when the department agents land, since
#: they will call far more often than a person does.
DEFAULT_PER_OPERATOR_USD = 10.0
DEFAULT_GLOBAL_USD = 60.0

#: The velocity window, and the two limits over it.
#:
#: A monthly ceiling is not a brake. A runaway agent loop -- the ordinary
#: failure mode of an agent that can call itself -- spends the whole monthly
#: global in minutes, and the ceiling is the only thing that ever stops it. By
#: then the month is gone and the AI is off until the period rolls.
VELOCITY_WINDOW_S = 3600.0

#: Spend velocity as a FRACTION of the configured monthly ceiling, rather than
#: as a second set of dollar figures. It then tracks whatever a superadmin sets,
#: and there is no second number to keep in step with the first.
DEFAULT_VELOCITY_FRACTION = 0.25

#: Calls per window, and this one is not optional.
#:
#: Local inference costs nothing: FREE_PROVIDERS is {"ollama"} and OllamaAdapter
#: returns cost_usd=0.0, so a local call records charge(operator, 0.0). A
#: spend-based limit is therefore STRUCTURALLY BLIND to a local runaway loop --
#: it can spin at full speed forever without moving a dollar figure. The call
#: count is the only thing that sees it.
#:
#: 120/hour is a sustained rate, not a burst allowance. The separation it draws
#: is the point: a person working hard peaks around one call a minute, while a
#: loop does thousands an hour. 120 sits above the first and far below the
#: second, so it catches a runaway within a minute or two without ever being
#: reached by real use.
#:
#: The two limits do different jobs and it is worth being explicit about which:
#: the spend ceilings are COST control, and this is the RUNAWAY catch — and the
#: only one of the two that can see a local loop at all, since local calls
#: move no money.
DEFAULT_MAX_CALLS_PER_WINDOW = 120

_per_operator_usd: float | None = None
_global_usd: float | None = None
_spend: dict[str, float] = defaultdict(float)
_period: str = ""

#: The shared, durable counter, when a deployment installs one.
#:
#: Without it `_spend` and `_recent` are process-local module globals, which
#: broke the ceiling two ways: a restart reset the month to $0, and every
#: additional `API_WORKERS` process got its own full allowance, so the real cap
#: was N times the configured one with nothing to indicate it.
#:
#: `_spend` stays in use even with a store installed -- as the local view during
#: an outage, added on top of `_floor` below.
_STORE: Any | None = None

#: The last per-operator spend read successfully from the shared store.
#:
#: During an outage the local `_spend` starts from whatever this process has
#: charged since, which is close to zero -- so falling back to it alone would
#: hand out a fresh budget for the duration of the incident. Degrading to the
#: most accurate answer still available beats degrading to the most permissive.
_floor: dict[str, float] = defaultdict(float)

#: (timestamp, operator, cost) for the rolling window. Monotonic, so a clock
#: correction cannot empty the window or freeze it full.
_recent: deque[tuple[float, str, float]] = deque()


# ── the eval runner's own lane (ADR 0064 item 4) ─────────────────────────────
#
# A benchmark run is thousands of calls, and DEFAULT_MAX_CALLS_PER_WINDOW is
# the runaway catch for real users. Raising it for evals would weaken it for
# everyone, so the eval runner gets a separate lane with its own numbers, its
# own counters and its own audit. Three properties, each tested in
# tests/unit/test_eval_budget_lane.py:
#
# * OFF unless the owner set every number. There are no numeric defaults in
#   code: with any variable missing, non-finite or <= 0 the lane does not exist
#   and `eval-runner` is metered by the ordinary lane, exactly as before.
# * Selected by identity in-process, never by a request field: the operator
#   must be EVAL_LANE_OPERATOR *and* the call must run inside
#   `eval_lane_session()`, which only `ai/evals/` opens. A user whose `sub`
#   were `eval-runner` gets the ordinary lane, and so does any other operator
#   inside a session.
# * Lane traffic never touches `_spend`, `_recent`, `_floor` or `_STORE`, so it
#   neither draws down nor shares any real-user allowance.
#
# Limits: the lane's counters are process-local. A restart resets the month's
# lane totals (the audit list resets too; the gateway's own call audit still
# records every call). For that reason a PAID lane attempt is refused in
# production/staging, where paid traffic needs a shared durable counter; free
# local calls are admitted there under the lane's caps.

#: The eval runner's operator identity (`ai/evals/runner.py::EVAL_OPERATOR`).
EVAL_LANE_OPERATOR = "eval-runner"

#: Owner configuration. Every one must be set to a positive finite number.
EVAL_LANE_ENV_CALLS_PER_WINDOW = "AI_EVAL_LANE_MAX_CALLS_PER_WINDOW"
EVAL_LANE_ENV_MONTHLY_USD = "AI_EVAL_LANE_MONTHLY_USD"
EVAL_LANE_ENV_CALLS_PER_MONTH = "AI_EVAL_LANE_MAX_CALLS_PER_MONTH"


@dataclass(frozen=True)
class EvalLaneLimits:
    """The lane's numbers, as the owner configured them."""

    calls_per_window: int
    monthly_usd: float
    calls_per_month: int

    @property
    def window_usd(self) -> float:
        """Spend velocity, the same fraction of the ceiling users get."""
        return self.monthly_usd * DEFAULT_VELOCITY_FRACTION


def _positive_int(raw: str | None) -> int | None:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _positive_float(raw: str | None) -> float | None:
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def eval_lane_limits() -> EvalLaneLimits | None:
    """The configured lane, or None when any number is missing or invalid."""
    calls = _positive_int(os.getenv(EVAL_LANE_ENV_CALLS_PER_WINDOW))
    usd = _positive_float(os.getenv(EVAL_LANE_ENV_MONTHLY_USD))
    monthly_calls = _positive_int(os.getenv(EVAL_LANE_ENV_CALLS_PER_MONTH))
    if calls is None or usd is None or monthly_calls is None:
        return None
    return EvalLaneLimits(calls, usd, monthly_calls)


#: The in-process capability. Holds the limits snapshotted when the session
#: opened, so `check` and `charge` inside one session always agree on the lane.
_EVAL_LANE: contextvars.ContextVar[EvalLaneLimits | None] = contextvars.ContextVar(
    "hopefx_eval_budget_lane", default=None
)


@contextlib.contextmanager
def eval_lane_session() -> Iterator[EvalLaneLimits | None]:
    """Open the eval lane for calls made as EVAL_LANE_OPERATOR in this context.

    Only `ai/evals/` may call this (a static test enforces it). Yields the
    limits in force, or None when the lane is not configured -- in which case
    nothing changes and the ordinary lane meters the calls. A context variable
    does not cross a plain `threading.Thread`, so a fan-out silently gets the
    ordinary lane rather than the eval one; run eval calls sequentially.
    """
    limits_now = eval_lane_limits()
    token = _EVAL_LANE.set(limits_now)
    try:
        yield limits_now
    finally:
        _EVAL_LANE.reset(token)


def _lane_for(operator: str) -> EvalLaneLimits | None:
    if operator != EVAL_LANE_OPERATOR:
        return None
    return _EVAL_LANE.get()


def eval_lane_active(operator: str) -> bool:
    """Whether a call by `operator` here would be metered by the eval lane."""
    return _lane_for(operator) is not None


#: Lane counters. Never shared with the real-user counters above.
_eval_recent: deque[tuple[float, float]] = deque()
_eval_month: dict[str, list[float]] = {}
_eval_audit: list[dict[str, Any]] = []


def _lane_audit(event: str, cost: float, reason: str) -> None:
    record = {
        "at": datetime.now(UTC).isoformat(),
        "operator": EVAL_LANE_OPERATOR,
        "event": event,
        "cost_usd": cost,
        "period": _current_period(),
        "reason": reason,
    }
    _eval_audit.append(record)
    log = _lane_logger.error if event == "refused" else _lane_logger.info
    log("ai.gateway.budget.eval_lane: %s cost=%.6f %s", event, cost, reason)


def _lane_month() -> list[float]:
    """[usd, calls] for the current period."""
    return _eval_month.setdefault(_current_period(), [0.0, 0.0])


def _lane_window() -> list[tuple[float, float]]:
    cutoff = _monotonic() - VELOCITY_WINDOW_S
    while _eval_recent and _eval_recent[0][0] < cutoff:
        _eval_recent.popleft()
    return list(_eval_recent)


def _lane_check(lane: EvalLaneLimits, estimated_usd: float) -> tuple[bool, str]:
    usd, calls = _lane_month()
    window = _lane_window()
    reason = ""
    if usd >= lane.monthly_usd or estimated_usd > lane.monthly_usd - usd:
        reason = f"eval lane monthly budget exhausted: {usd:.2f} of {lane.monthly_usd:.2f} USD"
    elif calls >= lane.calls_per_month:
        reason = f"eval lane monthly call cap reached: {int(calls)} of {lane.calls_per_month}"
    elif len(window) >= lane.calls_per_window:
        reason = (
            f"eval lane call rate exceeded: {len(window)} calls in the last "
            f"{VELOCITY_WINDOW_S / 60:.0f} minutes (limit {lane.calls_per_window})"
        )
    elif sum(c for _t, c in window) + estimated_usd > lane.window_usd:
        reason = f"eval lane spend velocity exceeded (limit {lane.window_usd:.2f} USD per window)"
    if reason:
        _lane_audit("refused", estimated_usd, reason)
        return False, reason
    _lane_audit("admitted", estimated_usd, "within eval lane budget")
    return True, "within eval lane budget"


def _lane_charge(cost: float) -> None:
    month = _lane_month()
    month[0] += cost
    month[1] += 1
    _lane_window()
    _eval_recent.append((_monotonic(), cost))
    _lane_audit("charged", cost, "")


def eval_lane_status() -> dict[str, Any]:
    """The lane's numbers and counters, read apart from real-user traffic."""
    lane = eval_lane_limits()
    usd, calls = _eval_month.get(_current_period(), [0.0, 0.0])
    window = _lane_window()
    return {
        "configured": lane is not None,
        "limits": None
        if lane is None
        else {
            "calls_per_window": lane.calls_per_window,
            "monthly_usd": lane.monthly_usd,
            "calls_per_month": lane.calls_per_month,
            "window_usd": lane.window_usd,
        },
        "month_usd": usd,
        "month_calls": int(calls),
        "window_calls": len(window),
        "window_usd": sum(c for _t, c in window),
        "durable": False,
    }


def eval_lane_audit() -> tuple[dict[str, Any], ...]:
    """The lane's own audit, oldest first (process-local)."""
    return tuple(dict(r) for r in _eval_audit)


@runtime_checkable
class BudgetStore(Protocol):
    """A counter that outlives one process and is shared between workers.

    Deployed paid calls require an atomic reservation; a Redis outage blocks
    dispatch rather than handing each worker its own fresh spending ceiling.
    """

    #: Reported by `store_is_shared()`. A store that is durable but per-process
    #: would fix the restart case and not the worker case; the flag keeps the
    #: two claims separate.
    shared: bool

    def get_spend(self, period: str) -> dict[str, float]: ...
    def add_spend(self, period: str, operator: str, cost: float) -> None: ...
    def record_event(self, ts: float, operator: str, cost: float) -> None: ...
    def window_events(self, since_ts: float) -> list[tuple[float, str, float]]: ...


@dataclass(frozen=True)
class Reservation:
    """An admitted paid vendor attempt; its token can be settled exactly once."""

    token: str
    operator: str
    estimated_usd: float
    period: str


def _requires_shared_store() -> bool:
    """Deployed paid traffic must share a counter across workers and restarts."""
    return os.getenv("APP_ENV", "development").strip().lower() in {"production", "staging"}


def reserve(operator: str, estimated_usd: float) -> Reservation | None:
    """Atomically admit and hold one paid attempt before contacting the vendor.

    None is a development-only compatibility path for a local counter. A
    deployed service refuses if Redis is absent, unhealthy or lacks the atomic
    reservation contract; it cannot silently hand out a new budget per worker.
    """
    if not math.isfinite(estimated_usd) or estimated_usd <= 0:
        raise ValueError("a paid attempt requires a positive finite reservation")
    lane = _lane_for(operator)
    if lane is not None:
        if _requires_shared_store():
            _lane_audit("refused", estimated_usd, "paid attempt in a deployed environment")
            raise RuntimeError(
                "eval lane has no shared durable counter; paid eval attempts are refused in deployed environments"
            )
        allowed, reason = _lane_check(lane, estimated_usd)
        if not allowed:
            raise ValueError(reason)
        return None
    if _STORE is not None and getattr(_STORE, "shared", False) and hasattr(_STORE, "reserve"):
        try:
            period = _current_period()
            per_operator, global_ceiling = limits()
            per_velocity, global_velocity = velocity_limits()
            result = _STORE.reserve(
                period,
                operator,
                estimated_usd,
                per_operator,
                global_ceiling,
                per_velocity,
                global_velocity,
                max_calls_per_window(),
                VELOCITY_WINDOW_S,
            )
        except Exception as exc:
            _store_failed("reserve", exc)
            if _requires_shared_store():
                raise RuntimeError("shared AI budget store unavailable") from exc
        else:
            if not result[0]:
                raise ValueError(str(result[1]))
            return Reservation(str(result[1]), operator, estimated_usd, period)
    if _requires_shared_store():
        raise RuntimeError("shared AI budget store unavailable")
    allowed, reason = check(operator, estimated_usd)
    if not allowed:
        raise ValueError(reason)
    return None


def settle(reservation: Reservation | None, operator: str, actual_usd: float) -> None:
    """Replace a held amount with billed usage, including uncertain failures."""
    if not math.isfinite(actual_usd) or actual_usd < 0:
        raise ValueError("billed usage must be finite and nonnegative")
    if reservation is None:
        charge(operator, actual_usd)
        return
    if reservation.operator != operator:
        raise ValueError("reservation operator mismatch")
    if _STORE is None:
        raise RuntimeError("shared AI budget store unavailable during settlement")
    # Redis implements an idempotent atomic transition. No local fallback can
    # safely settle across processes; the pending hold remains conservative.
    _STORE.settle(reservation.period, reservation.token, operator, actual_usd)


def set_store(store: Any | None) -> None:
    """Install (or remove) the shared counter."""
    global _STORE
    _STORE = store


def store_is_shared() -> bool:
    """Whether the ceiling actually binds across restarts and workers."""
    return bool(getattr(_STORE, "shared", False)) if _STORE is not None else False


def _store_failed(op: str, exc: Exception) -> None:
    """One place, so an outage can never be reported quietly.

    ERROR rather than warning: while this is firing the monthly ceiling is
    being enforced against one worker's partial view, so the effective cap is
    looser than the configured one. That is a change in what the platform is
    willing to spend, and it belongs where somebody sees it.
    """
    logger.error(
        "ai.gateway.budget: shared store unavailable during %s (%s) — falling back to "
        "this worker's local view; the ceiling is under-counting until it returns",
        op,
        exc,
    )


def _monotonic() -> float:
    """Indirected so a test can advance the window without sleeping an hour."""
    return time.monotonic()


def _expire_window() -> None:
    cutoff = _monotonic() - VELOCITY_WINDOW_S
    while _recent and _recent[0][0] < cutoff:
        _recent.popleft()


def velocity_limits() -> tuple[float, float]:
    """(per operator, global) USD permitted within one window."""
    per_operator, global_ceiling = limits()
    fraction = DEFAULT_VELOCITY_FRACTION
    try:
        from api.superadmin.platform import _load_platform_config

        config = _load_platform_config() or {}
        fraction = float(config.get("ai_budget_velocity_fraction", DEFAULT_VELOCITY_FRACTION))
    except Exception as exc:  # a config read must not remove the brake
        logger.warning("ai.gateway.budget: velocity config unreadable (%s); using defaults", exc)
    fraction = min(max(fraction, 0.0), 1.0)
    return per_operator * fraction, global_ceiling * fraction


def max_calls_per_window() -> int:
    try:
        from api.superadmin.platform import _load_platform_config

        config = _load_platform_config() or {}
        return max(1, int(config.get("ai_budget_max_calls_per_window", DEFAULT_MAX_CALLS_PER_WINDOW)))
    except Exception:
        return DEFAULT_MAX_CALLS_PER_WINDOW


def _window() -> list[tuple[float, str, float]]:
    """Events inside the velocity window, shared across workers when possible.

    A rate limit that only sees one worker's calls is not a rate limit: with
    four workers a 120-call ceiling permitted 480. The shared store is
    authoritative; the local deque is the fallback.
    """
    _expire_window()
    if _STORE is None:
        return list(_recent)
    try:
        return [tuple(e) for e in _STORE.window_events(_monotonic() - VELOCITY_WINDOW_S)]
    except Exception as exc:
        _store_failed("window_events", exc)
        return list(_recent)


def recent_spend(operator: str | None = None) -> float:
    """USD spent within the window, for one operator or everyone."""
    return sum(cost for _ts, who, cost in _window() if operator is None or who == operator)


def recent_calls(operator: str | None = None) -> int:
    """Calls made within the window, for one operator or everyone."""
    return sum(1 for _ts, who, _cost in _window() if operator is None or who == operator)


def _velocity_refusal(operator: str, estimated_usd: float) -> str | None:
    """A reason to refuse on rate, or None."""
    calls_ceiling = max_calls_per_window()
    if recent_calls(operator) >= calls_ceiling:
        return (
            f"call rate exceeded: {recent_calls(operator)} calls in the last "
            f"{VELOCITY_WINDOW_S / 60:.0f} minutes (limit {calls_ceiling})"
        )

    per_operator_cap, global_cap = velocity_limits()
    operator_recent = recent_spend(operator)
    if operator_recent + estimated_usd > per_operator_cap:
        return (
            f"spend velocity exceeded: {operator_recent:.2f} USD in the last "
            f"{VELOCITY_WINDOW_S / 60:.0f} minutes (limit {per_operator_cap:.2f})"
        )

    total_recent = recent_spend(None)
    if total_recent + estimated_usd > global_cap:
        return (
            f"global spend velocity exceeded: {total_recent:.2f} USD in the last "
            f"{VELOCITY_WINDOW_S / 60:.0f} minutes (limit {global_cap:.2f})"
        )
    return None


def _current_period() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def set_limits(*, per_operator_usd: float, global_usd: float) -> None:
    """Override the ceilings (settings, or a test)."""
    global _per_operator_usd, _global_usd
    _per_operator_usd, _global_usd = per_operator_usd, global_usd


def limits() -> tuple[float, float]:
    """The ceilings in force: (per operator, global), monthly USD."""
    if _per_operator_usd is not None and _global_usd is not None:
        return _per_operator_usd, _global_usd
    try:
        from api.superadmin.platform import _load_platform_config

        config = _load_platform_config() or {}
        return (
            float(config.get("ai_budget_per_operator_usd", DEFAULT_PER_OPERATOR_USD)),
            float(config.get("ai_budget_global_usd", DEFAULT_GLOBAL_USD)),
        )
    except Exception as exc:  # a config read must not remove the ceiling
        logger.warning("ai.gateway.budget: config unreadable (%s); using defaults", exc)
        return DEFAULT_PER_OPERATOR_USD, DEFAULT_GLOBAL_USD


def _roll_period() -> None:
    global _period
    now = _current_period()
    if now != _period:
        _spend.clear()
        _period = now


def _shared_spend() -> dict[str, float] | None:
    """The month's spend from the shared store, or None if it cannot be read."""
    if _STORE is None:
        return None
    try:
        snapshot = dict(_STORE.get_spend(_current_period()))
    except Exception as exc:
        _store_failed("get_spend", exc)
        return None
    # Remember it: during a later outage this is the floor the local view is
    # added to, rather than restarting the month's count from zero.
    for who, amount in snapshot.items():
        _floor[who] = max(_floor[who], float(amount))
    return snapshot


def spent(operator: str) -> float:
    _roll_period()
    snapshot = _shared_spend()
    if snapshot is not None:
        return float(snapshot.get(operator, 0.0))
    # Outage (or no store): last known shared value, plus whatever this worker
    # has charged since. Never less than what the store last reported.
    return max(_floor[operator], 0.0) + _spend[operator] if _STORE is not None else _spend[operator]


def total_spent() -> float:
    _roll_period()
    snapshot = _shared_spend()
    if snapshot is not None:
        return sum(float(v) for v in snapshot.values())
    if _STORE is not None:
        operators = set(_floor) | set(_spend)
        return sum(max(_floor[o], 0.0) + _spend[o] for o in operators)
    return sum(_spend.values())


def check(operator: str, estimated_usd: float = 0.0) -> tuple[bool, str]:
    """(allowed, reason). Called before the request is issued."""
    lane = _lane_for(operator)
    if lane is not None:
        return _lane_check(lane, estimated_usd)
    _roll_period()
    per_operator, global_ceiling = limits()
    # Headroom, not "would this call exceed it". `spend + estimate > ceiling`
    # let a ceiling of 0.00 through whenever the estimate was 0.00 -- and the
    # estimate IS 0.00 by default, because a call's cost is not known until the
    # provider answers. A ceiling of zero has to mean no spend permitted, so the
    # test is whether any headroom remains at all.
    # `spent()`, not `_spend[operator]`: the latter is this worker's local
    # counter and reads 0.00 in a freshly restarted process, which is precisely
    # how a restart used to hand the operator their whole ceiling back.
    operator_spend = spent(operator)
    operator_headroom = per_operator - operator_spend
    if operator_headroom <= 0 or estimated_usd > operator_headroom:
        return False, (f"operator budget exhausted: {operator_spend:.2f} of {per_operator:.2f} USD this month")
    global_headroom = global_ceiling - total_spent()
    if global_headroom <= 0 or estimated_usd > global_headroom:
        return False, (f"global budget exhausted: {total_spent():.2f} of {global_ceiling:.2f} USD this month")

    # The brake, checked last so an exhausted monthly ceiling still reports
    # itself as exhausted rather than as "too fast" — they are different
    # problems and an operator needs to know which one they have.
    velocity_reason = _velocity_refusal(operator, estimated_usd)
    if velocity_reason:
        logger.error("ai.gateway.budget: refusing %s — %s", operator, velocity_reason)
        return False, velocity_reason

    return True, "within budget"


def charge(operator: str, cost_usd: float) -> None:
    if _lane_for(operator) is not None:
        _lane_charge(max(0.0, cost_usd))
        return
    _roll_period()
    cost = max(0.0, cost_usd)
    now = _monotonic()

    charged_remotely = False
    if _STORE is not None:
        try:
            _STORE.add_spend(_current_period(), operator, cost)
            _floor[operator] += cost
            charged_remotely = True
        except Exception as exc:
            _store_failed("add_spend", exc)

    # The local counter is kept in BOTH cases. With the store healthy it is
    # redundant and harmless; during an outage it is the only record this
    # worker has, and it is what gets added to `_floor` in `spent()`.
    if not charged_remotely:
        _spend[operator] += cost

    # Recorded even when the cost is zero: a free local call still consumes the
    # call-rate allowance, and that is the only limit a local runaway loop can
    # ever trip.
    _expire_window()
    _recent.append((now, operator, cost))
    if _STORE is not None:
        try:
            _STORE.record_event(now, operator, cost)
        except Exception as exc:
            _store_failed("record_event", exc)


def reset_for_testing() -> None:
    """Reset every process-local counter, including the installed store.

    Also stands in for "this worker restarted" in the tests: what survives a
    call to this is exactly what a real restart would leave behind, which is
    the shared store and nothing else.
    """
    global _per_operator_usd, _global_usd, _period
    _per_operator_usd = _global_usd = None
    _spend.clear()
    _recent.clear()
    _floor.clear()
    _period = ""
    _eval_recent.clear()
    _eval_month.clear()
    _eval_audit.clear()
    set_store(None)


__all__ = [
    "BudgetStore",
    "DEFAULT_GLOBAL_USD",
    "DEFAULT_MAX_CALLS_PER_WINDOW",
    "DEFAULT_PER_OPERATOR_USD",
    "DEFAULT_VELOCITY_FRACTION",
    "EVAL_LANE_ENV_CALLS_PER_MONTH",
    "EVAL_LANE_ENV_CALLS_PER_WINDOW",
    "EVAL_LANE_ENV_MONTHLY_USD",
    "EVAL_LANE_OPERATOR",
    "VELOCITY_WINDOW_S",
    "EvalLaneLimits",
    "charge",
    "check",
    "eval_lane_active",
    "eval_lane_audit",
    "eval_lane_limits",
    "eval_lane_session",
    "eval_lane_status",
    "limits",
    "max_calls_per_window",
    "recent_calls",
    "recent_spend",
    "reserve",
    "reset_for_testing",
    "settle",
    "set_limits",
    "set_store",
    "store_is_shared",
    "spent",
    "total_spent",
    "velocity_limits",
]
