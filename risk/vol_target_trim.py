# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The vol-target trimmer (ADR 0072 D3; design section 9a): a reduce-only automatic order path.

When an account's measured portfolio volatility rises above the target, each
open position is cut back to

    target_i = floor_to_lot(|qty_i| * s_i),   s_i = min(1, sigma_target / sigma_p, budget / c_i)
    trim_i   = |qty_i| - target_i                                  (0 <= trim_i <= |qty_i|)

by a PARTIAL CLOSE of that position on its own side. It never opens, adds,
reverses or increases anything; a fall in volatility produces no order.

Fail closed means NO trim. An unmeasured volatility, an unreadable config, a
stale quote, an active kill switch, a halt, an invariant refusal or an
unreadable state file each produce nothing but a ledger entry. Flattening a
book on a data outage is itself a risk event.

Every decision is written to the decision ledger. Rate limits (one trim per
position per ``VOL_TARGET_TRIM_MIN_INTERVAL``, at most ``VOL_TARGET_TRIM_MAX_PER_DAY``
per account per UTC day) and suspensions live in a JSON state file. Cooperating
workers must share a filesystem with reliable POSIX locking and atomic rename;
this does not guarantee recovery after storage loss or power failure. Each trim carries the deterministic idempotency key
``trim:<account>:<position_id>:<estimate_bar_ts>``; an unknown broker outcome
marks the key unknown, sends nothing more on any key, and suspends that
account's trimmer until an operator releases it.

The executor is given its broker call and its gates (``TrimGates``) by the
caller, so this module imports nothing from the API layer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import threading
import uuid
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any

import numpy as np

from risk import vol_target as vt

logger = logging.getLogger(__name__)


def _env_float(name: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(os.getenv(name, str(default)))
    except ValueError:
        return default
    return v if math.isfinite(v) and lo <= v <= hi else default


def min_interval() -> timedelta:
    return timedelta(hours=_env_float("VOL_TARGET_TRIM_MIN_INTERVAL_HOURS", 4.0, 1.0, 168.0))


def max_per_day() -> int:
    return int(_env_float("VOL_TARGET_TRIM_MAX_PER_DAY", 3, 1, 3))


def min_fraction() -> Decimal:
    # Hysteresis: a trim smaller than this share of the position is noise.
    return Decimal(repr(_env_float("VOL_TARGET_TRIM_MIN_FRACTION", 0.10, 0.01, 0.5)))


# ── Planning (pure) ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TrimPosition:
    position_id: str
    symbol: str
    signed_quantity: float
    price: float


@dataclass(frozen=True)
class TrimPlan:
    position_id: str
    symbol: str
    close_side: str  # the side of the closing trade: SELL for a long, BUY for a short
    quantity: Decimal  # |position| before
    trim: Decimal
    target: Decimal
    scale: Decimal
    binding: str
    estimate_bar_ts: int

    def key(self, account: str) -> str:
        return f"trim:{account}:{self.position_id}:{self.estimate_bar_ts}"


def plan_trims(
    *,
    positions: Sequence[TrimPosition],
    equity: float,
    bars_by_symbol: Mapping[str, Sequence[Any] | None],
    config: vt.VolTargetConfig,
    now: float,
    lot_step: Decimal = vt.DEFAULT_LOT_STEP,
    hysteresis: Decimal | None = None,
) -> tuple[list[TrimPlan], str | None]:
    """``(plans, None)`` or ``([], "vol_target_trim:skipped:<reason>")``. Never raises."""
    try:
        return _plan(positions, equity, bars_by_symbol, config, now, lot_step, hysteresis), None
    except vt.VolTargetRefusal as exc:
        return [], f"vol_target_trim:skipped:{exc.reason}"
    except Exception as exc:
        logger.error("vol_target_trim: planning raised %s", type(exc).__name__, exc_info=True)
        return [], f"vol_target_trim:skipped:vol_target:error:{type(exc).__name__}"


def _plan(
    positions: Sequence[TrimPosition],
    equity: float,
    bars_by_symbol: Mapping[str, Sequence[Any] | None],
    config: vt.VolTargetConfig,
    now: float,
    lot_step: Decimal,
    hysteresis: Decimal | None,
) -> list[TrimPlan]:
    band = min_fraction() if hysteresis is None else hysteresis
    live = []
    for p in positions:
        q, px = vt._real_number(p.signed_quantity), vt._real_number(p.price)
        if q is None or px is None or px <= 0:
            raise vt.VolTargetRefusal("book_unmeasured")
        if q != 0:
            live.append(p)
    if not live:
        return []
    e = vt._real_number(equity)
    if e is None or e <= 0:
        raise vt.VolTargetRefusal("equity_unmeasured")
    symbols = sorted({vt._norm_symbol(p.symbol) for p in live})
    closes = {s: vt.daily_closes(s, bars_by_symbol.get(s), now) for s in symbols}
    names, cov = vt.ewma_covariance(closes)
    estimate_day = min(int(days[-1]) for days, _ in closes.values())
    idx = {s: i for i, s in enumerate(names)}
    w = np.zeros(len(names))
    for p in live:
        w[idx[vt._norm_symbol(p.symbol)]] += p.signed_quantity * p.price / e
    sp = vt.portfolio_vol(w, cov)
    s_port = 1.0 if sp <= 0 else min(1.0, config.portfolio_target / sp)
    plans: list[TrimPlan] = []
    for p in live:
        i = idx[vt._norm_symbol(p.symbol)]
        ci = vt.contribution(w, cov, i)
        s_pos = 1.0 if ci <= 0 else min(1.0, config.position_budget / ci)
        s = min(s_port, s_pos)
        qty = vt._to_decimal(abs(p.signed_quantity))
        scale = Decimal(repr(max(0.0, min(1.0, s)))).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
        target = (qty * scale).quantize(lot_step, rounding=ROUND_DOWN)
        trim = qty - target
        if trim <= 0 or trim < qty * band:
            continue
        if not (Decimal(0) < trim <= qty):  # never reverses, never adds
            raise vt.VolTargetRefusal("trim_out_of_bounds")
        plans.append(
            TrimPlan(
                position_id=p.position_id,
                symbol=vt._norm_symbol(p.symbol),
                close_side="SELL" if p.signed_quantity > 0 else "BUY",
                quantity=qty,
                trim=trim,
                target=target,
                scale=scale,
                binding="portfolio_target" if s_port <= s_pos else "position_budget",
                estimate_bar_ts=estimate_day * 86400,
            )
        )
    return plans


# ── Durable state: rate limits and suspensions ──────────────────────────────


class TrimStateUnreadable(RuntimeError):
    pass


class TrimState:
    """A JSON file with cooperating POSIX file locks. Unreadable = no trims.

    All writers must share a filesystem with reliable flock and atomic rename.
    This is not a distributed lock for isolated volumes or unverified network filesystems.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        default = os.getenv("VOL_TARGET_TRIM_STATE") or "data/vol_target_trim_state.json"
        self.path = Path(path) if path else Path(default)
        self._lock = threading.Lock()

    @contextmanager
    def _guard(self) -> Iterator[None]:
        """Lock a stable sidecar, not the state inode replaced on each write."""
        with self._lock:
            try:
                import fcntl

                self.path.parent.mkdir(parents=True, exist_ok=True)
                lock_path = self.path.with_suffix(self.path.suffix + ".lock")
                with open(lock_path, "a+") as handle:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except (OSError, ImportError) as exc:
                raise TrimStateUnreadable("state lock or state write unavailable") from exc

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"accounts": {}}
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError) as exc:
            raise TrimStateUnreadable(str(exc)) from exc
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("accounts"), dict)
            or any(not isinstance(value, dict) for value in data["accounts"].values())
        ):
            raise TrimStateUnreadable("malformed state document")
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "w") as fh:
            fh.write(json.dumps(data, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def account(self, account: str) -> dict[str, Any]:
        with self._guard():
            return dict(self._load()["accounts"].get(account) or {})

    def suspended(self, account: str) -> dict[str, Any] | None:
        return self.account(account).get("suspended")

    def suspend(self, account: str, reason: str, position_id: str, key: str) -> None:
        with self._guard():
            data = self._load()
            acct = data["accounts"].setdefault(account, {})
            previous = acct.get("suspended")
            prior: list[dict[str, Any]] = []
            if previous is not None:
                if not isinstance(previous, dict) or not previous:
                    raise TrimStateUnreadable("bad suspension record")
                history = previous.get("prior_suspensions", [])
                if not isinstance(history, list) or any(not isinstance(item, dict) for item in history):
                    raise TrimStateUnreadable("bad suspension history")
                prior = [*history, {k: v for k, v in previous.items() if k != "prior_suspensions"}]
            current: dict[str, Any] = {
                "suspension_id": uuid.uuid4().hex,
                "reason": reason,
                "position_id": position_id,
                "key": key,
                "at": datetime.now(UTC).isoformat(),
            }
            if prior:
                current["prior_suspensions"] = prior
            acct["suspended"] = current
            self._save(data)

    def release(self, account: str, actor: str, expected: dict[str, Any]) -> bool:
        """Release only the exact suspension observed by the caller.

        The comparison and removal share the file lock. Older records without a
        suspension ID remain releasable by matching the whole stored record, but
        cannot be protected against a byte-for-byte restoration by old writers.
        """
        if not isinstance(expected, dict) or not expected:
            return False
        with self._guard():
            data = self._load()
            acct = data["accounts"].get(account)
            if not acct or acct.get("suspended") != expected:
                return False
            acct["released"] = {"by": actor, "at": datetime.now(UTC).isoformat(), "was": acct.pop("suspended")}
            self._save(data)
            return True

    @staticmethod
    def _rate_limit_reason(acct: dict[str, Any], position_id: str, now: datetime) -> str | None:
        last_trim = acct.get("last_trim", {})
        if not isinstance(last_trim, dict):
            raise TrimStateUnreadable("bad last-trim record")
        last = last_trim.get(position_id)
        if last:
            try:
                if now - datetime.fromisoformat(last) < min_interval():
                    return "position_interval"
            except (TypeError, ValueError) as exc:
                raise TrimStateUnreadable("bad timestamp") from exc
        count = acct.get("count", 0)
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise TrimStateUnreadable("bad attempt count")
        if acct.get("day") == now.date().isoformat() and count >= max_per_day():
            return "daily_cap"
        return None

    def rate_limited(self, account: str, position_id: str, now: datetime) -> str | None:
        return self._rate_limit_reason(self.account(account), position_id, now)

    def admit_attempt(self, account: str, position_id: str, now: datetime) -> str | None:
        """Check suspension and limits, then record the attempt under one file lock."""
        with self._guard():
            data = self._load()
            acct = data["accounts"].setdefault(account, {})
            if acct.get("suspended"):
                return "suspended"
            limited = self._rate_limit_reason(acct, position_id, now)
            if limited:
                return f"rate_limited:{limited}"
            acct.setdefault("last_trim", {})[position_id] = now.isoformat()
            day = now.date().isoformat()
            if acct.get("day") != day:
                acct["day"], acct["count"] = day, 0
            acct["count"] = int(acct.get("count", 0)) + 1
            self._save(data)
            return None

    def suspended_accounts(self) -> list[str]:
        try:
            with self._guard():
                accounts = self._load()["accounts"]
        except TrimStateUnreadable:
            return ["<state unreadable>"]
        return sorted(a for a, v in accounts.items() if v.get("suspended"))


# ── Execution ───────────────────────────────────────────────────────────────

CONFIRMED, REFUSED, UNKNOWN = "confirmed", "refused", "unknown"

# A failed suspension write must not silently re-enable this account in this
# process. This latch is not durable or shared; operators must reconcile before
# restart if the suspension could not be stored.
_SUSPENSION_FAILURES: set[str] = set()
_SUSPENSION_FAILURES_LOCK = threading.Lock()


def _suspend_uncertain(state: TrimState, account: str, plan: TrimPlan, key: str) -> None:
    try:
        state.suspend(account, "unknown_outcome", plan.position_id, key)
    except Exception:
        # Another concurrent successful write must never clear this failure.
        with _SUSPENSION_FAILURES_LOCK:
            _SUSPENSION_FAILURES.add(account)
        logger.critical(
            "vol_target_trim: suspension could not be persisted for %s; reconcile before restart",
            account,
            exc_info=True,
        )


def _mark_unknown_best_effort(idem: Any, account: str, key: str, body: Any, claim_id: str) -> None:
    try:
        idem.mark_unknown(account, key, body, claim_id)
    except Exception:
        logger.critical(
            "vol_target_trim: unknown idempotency state could not be persisted for %s", account, exc_info=True
        )


@dataclass
class TrimGates:
    """What the caller supplies. Each check answers ``None`` (pass) or a refusal reason."""

    kill_switch: Callable[[], str | None]
    halted: Callable[[str], str | None]  # account -> reason
    quote: Callable[[str, str], str | None]  # (account, symbol) -> reason
    invariants: Callable[[TrimPlan, str], str | None]  # (plan, account) -> reason
    partial_close: Callable[[str, str, Decimal], Awaitable[str]]  # -> CONFIRMED | REFUSED | UNKNOWN
    positions: Callable[[str], Awaitable[list[TrimPosition]]]
    equity: Callable[[str], Awaitable[float]]
    bars: Callable[[str], Awaitable[Sequence[Any]]]
    config: Callable[[], vt.VolTargetConfig] = field(default=vt.read_vol_target_config)
    idempotency: Any = None  # core.idempotency by default


def _ledger(account: str, outcome: str, reason: str, evidence: dict[str, Any]) -> None:
    try:
        from ai.ledger import decisions

        context = f"vol-target trim for account {account}"
        options = ("send the trim", "do not trim")
        if outcome == "sent":
            decisions.record(
                actor="risk.vol_target_trim",
                actor_kind="system",
                authority_tier="execute",
                context=context,
                options=options,
                chosen="send the trim",
                prediction="the position's contribution to portfolio volatility falls to its target",
                evidence={"outcome": outcome, "reason": reason, **evidence},
            )
        else:
            decisions.refuse(
                actor="risk.vol_target_trim",
                actor_kind="system",
                authority_tier="execute",
                context=context,
                options=options,
                by=reason,
                evidence={"outcome": outcome, **evidence},
            )
    except Exception as exc:
        logger.error("vol_target_trim: ledger write failed for %s (%s): %s", account, reason, exc)


def _plan_evidence(plan: TrimPlan) -> dict[str, Any]:
    return {
        "position_id": plan.position_id,
        "symbol": plan.symbol,
        "from_quantity": str(plan.quantity),
        "to_quantity": str(plan.target),
        "trim": str(plan.trim),
        "binding": plan.binding,
        "scale": str(plan.scale),
        "estimate_bar_ts": plan.estimate_bar_ts,
    }


async def run_cycle(
    account: str,
    gates: TrimGates,
    *,
    state: TrimState | None = None,
    now: datetime | None = None,
    timeout_s: float = 10.0,
) -> list[dict[str, Any]]:
    """One trim cycle for one paper account. Returns what happened, one entry per decision."""
    state = state or TrimState()
    now = now or datetime.now(UTC)
    out: list[dict[str, Any]] = []

    def skip(reason: str, plan: TrimPlan | None = None) -> list[dict[str, Any]]:
        ev = _plan_evidence(plan) if plan else {}
        _ledger(account, "skipped", reason, ev)
        out.append({"outcome": "skipped", "reason": reason, **ev})
        return out

    if not vt.trim_enabled():
        return skip("vol_target_trim:skipped:off")
    if vt.live_looking_reason() is not None:
        return skip(f"vol_target_trim:skipped:live_looking:{vt.live_looking_reason()}")
    with _SUSPENSION_FAILURES_LOCK:
        suspension_failed = account in _SUSPENSION_FAILURES
    if suspension_failed:
        return skip("vol_target_trim:skipped:suspension_unpersisted")
    try:
        if state.suspended(account):
            return skip("vol_target_trim:skipped:suspended")
    except TrimStateUnreadable:
        return skip("vol_target_trim:skipped:state_unreadable")
    why = gates.kill_switch()
    if why:
        return skip(f"vol_target_trim:skipped:kill_switch:{why}")
    why = gates.halted(account)
    if why:
        return skip(f"vol_target_trim:skipped:halted:{why}")
    try:
        config = gates.config()
        positions = await gates.positions(account)
        equity = await gates.equity(account)
        symbols = sorted({vt._norm_symbol(p.symbol) for p in positions})
        bars = {s: await gates.bars(s) for s in symbols}
    except vt.VolTargetRefusal as exc:
        return skip(f"vol_target_trim:skipped:{exc.reason}")
    except Exception as exc:
        return skip(f"vol_target_trim:skipped:inputs_unavailable:{type(exc).__name__}")

    plans, refusal = plan_trims(
        positions=positions, equity=equity, bars_by_symbol=bars, config=config, now=now.timestamp()
    )
    if refusal:
        return skip(refusal)

    idem = gates.idempotency
    if idem is None:
        from core import idempotency as idem

    for plan in plans:
        try:
            limited = state.rate_limited(account, plan.position_id, now)
        except TrimStateUnreadable:
            return skip("vol_target_trim:skipped:state_unreadable", plan)
        if limited:
            skip(f"vol_target_trim:skipped:rate_limited:{limited}", plan)
            continue
        why = gates.quote(account, plan.symbol)
        if why:
            skip(f"vol_target_trim:skipped:stale_quote:{why}", plan)
            continue
        why = gates.invariants(plan, account)
        if why:
            skip(f"vol_target_trim:skipped:invariant:{why}", plan)
            continue
        why = gates.kill_switch()  # re-read: it may have tripped during the cycle
        if why:
            return skip(f"vol_target_trim:skipped:kill_switch:{why}", plan)
        if not (Decimal(0) < plan.trim <= plan.quantity):
            skip("vol_target_trim:skipped:trim_out_of_bounds", plan)
            continue
        key = plan.key(account)
        body = {"position_id": plan.position_id, "trim": str(plan.trim), "side": plan.close_side}
        # A stale trim must not transition a replacement claim after state loss.
        import secrets

        claim_id = secrets.token_hex(16)
        try:
            replay = idem.begin(account, key, body, claim_id)
        except Exception as exc:  # IdempotencyConflict / KeyReused: a duplicate or an unknown key
            skip(f"vol_target_trim:skipped:duplicate:{type(exc).__name__}", plan)
            continue
        if replay is not None:
            skip("vol_target_trim:skipped:already_sent", plan)
            continue
        try:
            denied = state.admit_attempt(account, plan.position_id, now)
        except (TrimStateUnreadable, OSError):
            idem.release(account, key, claim_id)
            return skip("vol_target_trim:skipped:state_unwritable", plan)
        if denied:
            idem.release(account, key, claim_id)
            return skip(f"vol_target_trim:skipped:{denied}", plan)
        try:
            outcome = await asyncio.wait_for(gates.partial_close(account, plan.position_id, plan.trim), timeout_s)
        except asyncio.CancelledError:
            _suspend_uncertain(state, account, plan, key)
            _mark_unknown_best_effort(idem, account, key, body, claim_id)
            _ledger(account, "unknown", "vol_target_trim:cancelled_outcome_unknown", _plan_evidence(plan))
            raise
        except Exception as exc:
            logger.error("vol_target_trim: partial close outcome unknown for %s/%s: %s", account, key, exc)
            outcome = UNKNOWN
        ev = _plan_evidence(plan)
        if outcome == CONFIRMED:
            try:
                idem.complete(account, key, body, {"outcome": CONFIRMED, **ev}, claim_id)
            except Exception:
                logger.critical("vol_target_trim: confirmed close could not be recorded for %s", account, exc_info=True)
                _suspend_uncertain(state, account, plan, key)
                _mark_unknown_best_effort(idem, account, key, body, claim_id)
                _ledger(account, "unknown", "vol_target_trim:confirmation_unrecorded", ev)
                out.append({"outcome": "unknown", "reason": "vol_target_trim:confirmation_unrecorded", **ev})
                return out
            _ledger(account, "sent", "vol_target_trim:sent", ev)
            out.append({"outcome": "sent", "reason": "vol_target_trim:sent", **ev})
        elif outcome == REFUSED:
            idem.release(account, key, claim_id)
            _ledger(account, "refused", "vol_target_trim:refused_by_broker", ev)
            out.append({"outcome": "refused", "reason": "vol_target_trim:refused_by_broker", **ev})
        else:
            _suspend_uncertain(state, account, plan, key)
            _mark_unknown_best_effort(idem, account, key, body, claim_id)
            _ledger(account, "unknown", "vol_target_trim:unknown_outcome", ev)
            out.append({"outcome": "unknown", "reason": "vol_target_trim:unknown_outcome", **ev})
            return out  # nothing more for this account until an operator releases it
    return out


def health_status(state: TrimState | None = None) -> str:
    if not vt.trim_enabled():
        return "off"
    if vt.live_looking_reason() is not None:
        return "not_started:live_looking"
    with _SUSPENSION_FAILURES_LOCK:
        failed_count = len(_SUSPENSION_FAILURES)
    if failed_count:
        return f"on:paper:suspension_unpersisted:{failed_count}"
    suspended = (state or TrimState()).suspended_accounts()
    return f"on:paper:suspended:{len(suspended)}" if suspended else "on:paper"


def classify_partial_close_status(status_code: int | None) -> str:
    """Map the partial-close route's answer onto a trim outcome (502/504 are outcome-unknown)."""
    if status_code is None or status_code in (502, 504) or (status_code >= 500 and status_code != 503):
        return UNKNOWN
    if 200 <= status_code < 300:
        return CONFIRMED
    return REFUSED


def known_positions(rows: Iterable[Any]) -> list[TrimPosition]:
    """Broker positions → TrimPosition (side × |quantity|). Raises VolTargetRefusal on an unreadable row."""
    from core.side import UnknownSideError, normalise_side

    out = []
    for p in rows or []:
        side = getattr(p, "side", None)
        try:
            sign = 1 if normalise_side(getattr(side, "value", side)) == "BUY" else -1
            qty = float(getattr(p, "quantity", 0) or 0)
            price = float(getattr(p, "current_price", 0) or 0)
        except (UnknownSideError, TypeError, ValueError) as exc:
            raise vt.VolTargetRefusal("book_unmeasured") from exc
        pid = str(getattr(p, "id", "") or getattr(p, "symbol", ""))
        out.append(TrimPosition(pid, str(getattr(p, "symbol", "")), sign * abs(qty), price))
    return out
