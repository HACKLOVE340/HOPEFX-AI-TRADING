# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Markets & Execution. Spec §4 Cluster A.

**`place_order` and `cancel_order` have handlers here.** They were added by
97108ffcf, given the pre-trade gate by 626b2d093 (F277), and kept by owner
decision on 2026-11-23. They are `LIVE_TRADING` with `approval=True`, so the
tool bus refuses them without a registry-issued `ApprovalRef` AND without live
mode. **Nothing in production issues that approval today**, and the engine lookup
finds no running engine in the API process, so the path is unreachable outside
tests. Their existence is not evidence of live readiness: the OANDA adapter has
never been run against the venue, and the handlers skip the order route's
ledger, idempotency and per-user account (see `place_order`).

Because the handlers are importable plain functions, they must not depend on
the bus for their safety and must not report more than the broker told them.

**`sync_positions` reports divergence and corrects nothing.** "Sync" reads
naturally as "make them match", and making them match means opening or closing
positions to agree with the broker — an action on the money path wearing a
read's name. This returns the differences.

**The async problem, because it is a real trap.** Brokers expose
`async def get_positions`, and `ToolBus.invoke` calls handlers synchronously.
`asyncio.run()` raises inside a running loop, so a handler using it would pass
every unit test and fail inside the API process — the worst combination. These
run the coroutine on a worker thread when a loop is already running.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Final

logger = logging.getLogger(__name__)

#: Two position quantities closer than this are the same position. Float
#: quantities arrive from two systems that rounded them differently; an exact
#: comparison would report every position as mismatched forever.
QUANTITY_TOLERANCE: Final = 1e-9


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    """No result keys. An unavailable read must not answer the question."""
    return {"available": False, "reason": reason, **extra}


def _await(coro: Any) -> Any:
    """Resolve a coroutine from synchronous code, loop or no loop.

    `asyncio.run` is correct only when nothing else is running. Inside the API
    process there IS a loop, so the coroutine goes to a worker thread with its
    own loop instead of raising.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _symbols(positions: Any, *, allow_keyed: bool = False) -> dict[str, float]:
    """Return measured signed net quantity per symbol, or refuse the snapshot.

    Supports the repository's position objects, OANDA/IBKR dictionary rows,
    and tracker dictionaries keyed by symbol. Unknown or malformed entries
    invalidate the whole reading; they are never silently treated as flat.
    """
    from collections.abc import Mapping

    if allow_keyed and isinstance(positions, Mapping):
        rows = positions.values()
    elif isinstance(positions, (list, tuple)):
        rows = positions
    else:
        raise ValueError("positions must be a measured collection")

    out: dict[str, float] = {}
    for position in rows:

        def read(name: str) -> Any:
            return position.get(name) if isinstance(position, Mapping) else getattr(position, name, None)

        symbol = read("symbol") or read("instrument")
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("position symbol is unmeasured")
        symbol = symbol.strip()

        # These fields have a signed-net contract in the corresponding broker
        # adapters. quantity is a magnitude in shared Position objects, so it
        # needs an explicit side except when it is exactly zero.
        field, value = next(
            ((name, read(name)) for name in ("net_units", "position", "units", "quantity") if read(name) is not None),
            ("", None),
        )
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("position quantity is unmeasured")
        try:
            quantity = float(value)
        except (ValueError, OverflowError) as exc:
            raise ValueError("position quantity is unmeasured") from exc
        if not math.isfinite(quantity):
            raise ValueError("position quantity is unmeasured")

        side = read("side")
        if side is not None:
            side = getattr(side, "value", side)
            if not isinstance(side, str):
                raise ValueError("position direction is unmeasured")
            side = side.strip().lower()
            if side in ("buy", "long"):
                if quantity < 0:
                    raise ValueError("position direction conflicts with quantity")
            elif side in ("sell", "short"):
                if field in ("net_units", "position", "units") and quantity > 0:
                    raise ValueError("position direction conflicts with quantity")
                quantity = -abs(quantity)
            else:
                raise ValueError("position direction is unmeasured")
        elif field == "quantity" and quantity != 0:
            raise ValueError("position direction is unmeasured")

        combined = out.get(symbol, 0.0) + quantity
        if not math.isfinite(combined):
            raise ValueError("aggregate position quantity is unmeasured")
        out[symbol] = combined
    return out


def sync_positions(*, broker: Any = None, position_tracker: Any = None, **_: Any) -> dict[str, Any]:
    """Compare measured net positions only; neither mutates nor proves gross exposure."""
    if broker is None:
        return _unavailable("broker_unavailable")
    if position_tracker is None:
        return _unavailable("position_tracker_unavailable")

    try:
        remote_raw = broker.get_positions()
        remote_raw = _await(remote_raw) if asyncio.iscoroutine(remote_raw) else remote_raw
        remote = _symbols(remote_raw)
    except Exception as exc:
        logger.warning("markets_execution.sync_positions: broker read failed (%s)", exc)
        return _unavailable(f"broker_read_failed: {exc}")

    try:
        local = _symbols(position_tracker.get_all_positions(), allow_keyed=True)
    except Exception as exc:
        logger.warning("markets_execution.sync_positions: local read failed (%s)", exc)
        return _unavailable(f"local_read_failed: {exc}")

    mismatched = {
        symbol: {"local": local[symbol], "broker": remote[symbol]}
        for symbol in set(local) & set(remote)
        if abs(local[symbol] - remote[symbol]) > QUANTITY_TOLERANCE
    }

    return {
        "available": True,
        "comparison": "reported_signed_net_quantity_by_symbol",
        # Different adapters may report different units; neither unit
        # compatibility nor gross exposure or hedge agreement is established.
        "unit_compatibility": "unverified",
        "only_at_broker": sorted(set(remote) - set(local)),
        "only_local": sorted(set(local) - set(remote)),
        "quantity_mismatch": mismatched,
        "matching_reported_net_quantities": len(set(local) & set(remote)) - len(mismatched),
    }


def _process_broker() -> Any | None:
    """The broker the startup sequence installed, if any.

    `core/component_registry.py` registers `init_broker` under the name
    `broker`, which `setattr`s the instance onto `app_state`. The council was
    calling this handler with no argument and reporting `broker_unavailable` on
    a process that had a broker, because nothing here ever looked. Reading the
    installed instance is the difference between "no venue is configured" and
    "nobody asked the venue".
    """
    try:
        from core.app_state import app_state

        return getattr(app_state, "broker", None)
    except Exception as exc:  # pragma: no cover - import-time environment problem
        logger.debug("markets_execution: no process broker (%s)", exc)
        return None


def query_broker_status(*, broker: Any = None, **_: Any) -> dict[str, Any]:
    """Broker connection state.

    An absent broker is not a disconnected one: "nothing is configured" and
    "the venue dropped us" are different facts and an operator needs to tell
    them apart, so the first has no `connected` key at all.

    The process-wide broker is used when the caller passes none. Only a
    process that has no broker at all answers `available: False`.
    """
    broker = broker if broker is not None else _process_broker()
    if broker is None:
        return _unavailable("no broker is installed in this process")

    try:
        connected = bool(broker.is_connected())
    except Exception as exc:
        logger.warning("markets_execution.query_broker_status failed (%s)", exc)
        return _unavailable(f"status_read_failed: {exc}")

    # Paper is a mode, not a degraded venue: the operator needs to know which
    # one is answering before they read `connected` as a fact about a market.
    mode = str(getattr(broker, "mode", "") or "").lower()
    if not mode:
        mode = "paper" if "paper" in type(broker).__name__.lower() else "unknown"
    return {
        "available": True,
        "connected": connected,
        "broker": type(broker).__name__,
        "mode": mode,
    }


__all__ = [
    "BROKER_CALL_TIMEOUT_S",
    "PLACE_CONFIRMED",
    "PLACE_REFUSED",
    "BrokerOutcomeUnknown",
    "cancel_order",
    "place_order",
    "query_broker_status",
    "sync_positions",
]

#: How long a handler waits for the broker. Past it the outcome is UNKNOWN, not
#: "not placed": a Python thread cannot be cancelled, so the call keeps running
#: and may still reach the venue after the handler has answered.
BROKER_CALL_TIMEOUT_S: float = 30.0

#: A broker's answer to `place_order`, read with `brokers.cancel_outcome.interpret_broker_ack`.
#: The words mirror `api/trading.py::_record_fill`: a working order
#: (pending/open/accepted/new/submitted) was accepted by the venue, so it is placed;
#: rejected/error/cancelled is a refusal. Anything else is unknown. These belong in
#: `brokers/cancel_outcome.py` beside CLOSE_*/MODIFY_*; they are here because that
#: module is outside this change.
PLACE_CONFIRMED: Final = frozenset(
    {"filled", "partial", "partially_filled", "partial_fill", "pending", "open", "accepted", "new", "submitted"}
)
PLACE_REFUSED: Final = frozenset({"rejected", "error", "failed", "cancelled", "canceled"})

#: Same meaning as `api/trading.py::OrderOutcomeUnknown`.
_DO_NOT_RETRY: Final = (
    "The outcome is UNKNOWN: do not retry this order, with these or any other arguments, "
    "until its state has been checked with the broker."
)


class BrokerOutcomeUnknown(Exception):
    """The broker was asked, and what it did is not known."""


def _run_async(coro_factory, *, timeout: float | None = None):
    """Run a broker call from a sync handler, bounded, loop or no loop.

    `ToolBus.invoke` calls handlers synchronously. Broker methods may be
    `async def`, and `asyncio.run()` raises inside a running loop, so the call
    runs on a worker thread with its own loop.

    It runs on a worker thread in BOTH cases. The no-loop path used to call the
    broker inline with no bound at all, and the loop path joined for 30 s and
    then said "exceeded 30s" even when the worker had raised immediately, which
    turned a broker error into a fake timeout. Now: a worker still running at
    the deadline raises `BrokerOutcomeUnknown`; a worker that raised re-raises
    its own exception here.
    """
    limit = BROKER_CALL_TIMEOUT_S if timeout is None else timeout

    def _execute():
        """Call the factory, then await its result only if it is awaitable.

        The paper broker's `place_order` is SYNCHRONOUS — it returns an `Order` —
        while `oanda`/`mt5` answer with a coroutine. `asyncio.run` on a real value
        raises "a coroutine was expected", so the synchronous path used to fail
        AFTER the order had already filled. The handler then reported
        `order_placed: False` about a trade that had been executed, and a caller
        that trusted the field would retry and place a second one.
        """
        value = coro_factory()
        if inspect.isawaitable(value):
            return asyncio.run(value)
        return value

    outcome: dict[str, Any] = {}

    def _runner():
        try:
            outcome["value"] = _execute()
        except BaseException as exc:  # handed back to the caller below
            outcome["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True, name="markets-execution-broker-call")
    thread.start()
    thread.join(timeout=limit)
    if thread.is_alive():
        raise BrokerOutcomeUnknown(
            f"the broker did not answer within {limit:g}s and the call is still running, so it may yet reach the venue"
        )
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def _latch_exposure_unknown(why: str) -> None:
    """Tell the risk manager this process's exposure is no longer known.

    Adopted from `_latch_exposure_unknown` in 4ff88e214 (origin/arena/366e09af,
    `api/trading.py`): an answer that never arrived is a position nobody has
    measured, so the next order must not be sized against the old book.
    `PreTradeGate._check_position_state` reads this latch, so the next
    department order is refused until a broker reconciliation clears it. Only
    UNKNOWN outcomes latch; an explicit refusal means nothing moved.
    """
    try:
        from risk.manager import get_risk_manager

        get_risk_manager().mark_position_state_unknown(f"ai.departments.markets_execution: {why}")
    except Exception as exc:
        logger.critical("markets_execution: could not latch position state unknown (%s): %s", why, exc)


def _unknown(reason: str, **extra: Any) -> dict[str, Any]:
    """An outcome nobody can state. No `order_placed`/`order_cancelled` key: it is not False."""
    _latch_exposure_unknown(reason)
    return {
        "available": True,
        "outcome": "unknown",
        "retry_safe": False,
        "reason": f"{reason}. {_DO_NOT_RETRY}",
        **extra,
    }


def _refused(reason: str, **extra: Any) -> dict[str, Any]:
    """Proven not placed: refused before the broker was asked, or refused by it."""
    return {"available": True, "outcome": "refused", "order_placed": False, "reason": reason, **extra}


def _is_designed_refusal(exc: BaseException) -> bool:
    """A broker exception that proves nothing was submitted.

    Only the paper broker's `StalePriceError`, which `api/trading.py::_route_to_broker`
    also treats as a refusal: it declines to fill before any order exists.
    Every other exception from the broker call is UNKNOWN there and here.
    """
    from execution.broker_answers import is_designed_order_refusal

    return is_designed_order_refusal(exc)


def _answer_view(result: Any) -> tuple[Any, Any, Any]:
    """(what `interpret_broker_ack` reads, the order id, what to report back).

    `interpret_broker_ack` reads bools and dicts. A broker `Order` object is
    read through its status ENUM VALUE: `str(OrderStatus.REJECTED)` is
    "OrderStatus.REJECTED", which no status word matches.
    """
    if result is None or isinstance(result, bool):
        return result, None, repr(result)
    if isinstance(result, dict):
        return result, result.get("id") or result.get("order_id"), dict(result)
    status = getattr(result, "status", None)
    status = getattr(status, "value", status)
    raw: dict[str, Any] = {}
    success = getattr(result, "success", None)
    if isinstance(success, bool):
        raw["success"] = success
    if isinstance(status, str):
        raw["status"] = status
    order_id = getattr(result, "id", None) or getattr(result, "order_id", None)
    side = getattr(result, "side", None)
    view = {
        "id": order_id,
        "symbol": getattr(result, "symbol", None),
        "side": str(getattr(side, "value", side) or ""),
        "quantity": getattr(result, "quantity", None),
        "status": status,
    }
    return raw, order_id, view


def _read_place_answer(result: Any) -> dict[str, Any]:
    """Placed only on a confirmation that names an order; a refusal is a refusal."""
    # `ai` may not import `brokers` (package_register.toml), so the single reader
    # `brokers.cancel_outcome.interpret_broker_ack` is reached through `execution`.
    from execution.broker_answers import ack_outcome

    raw, order_id, view = _answer_view(result)
    outcome = ack_outcome(raw, PLACE_CONFIRMED, PLACE_REFUSED)
    if outcome == "confirmed":
        if order_id is None:
            # `_record_fill` calls a fill without an id "uncertain": there is no
            # order to look up, so nobody can check what happened.
            return _unknown("the broker confirmed but named no order id, so the order cannot be looked up", result=view)
        return {"available": True, "outcome": "placed", "order_placed": True, "result": view}
    if outcome == "refused":
        return _refused("the broker refused the order", result=view)
    return _unknown(f"the broker's answer ({type(result).__name__}) does not say whether an order exists", result=view)


def _resolve_engine() -> Any:
    """The already-running execution engine, or None.

    Looks for `ExecutionEngine._instance` and then an already-loaded
    `app.get_execution_engine`; it must never import an app to perform a lookup.
    Neither exists in this repository today (verified 2026-11-23), so in the API
    process this returns None and both order handlers answer
    `no_broker_configured`. The broker, the price and the positions an order is
    checked against are all read from this ONE object, so they cannot describe
    three different engines.
    """
    try:
        from execution.engine import ExecutionEngine

        engine = getattr(ExecutionEngine, "_instance", None)
        if engine is None:
            import sys

            # Importing app here can run startup validation and reconfigure
            # process logging. A lookup must inspect only already-loaded state.
            _app_module = sys.modules.get("app")
            accessor = getattr(_app_module, "get_execution_engine", None)
            if callable(accessor):
                engine = accessor()
            else:
                logger.debug("markets_execution: no app engine accessor")
        return engine
    except Exception as exc:
        logger.debug("markets_execution: engine resolution failed (%s)", exc)
    return None


def _broker_of(engine: Any) -> Any:
    """The broker behind *engine*, or None."""
    if engine is None:
        return None
    broker_mgr = getattr(engine, "_broker", None)
    if broker_mgr is None:
        return None
    return getattr(broker_mgr, "current_broker", broker_mgr)


def _resolve_broker() -> Any:
    """The active broker of the running execution engine, or None."""
    return _broker_of(_resolve_engine())


def _fresh_reference_price(engine: Any, symbol: str) -> tuple[float | None, str]:
    """(price, "") from the engine's last validated tick, or (None, why not).

    The pre-trade gate sizes a market order by a reference price, and its own
    `_reference_price` has no freshness test at all. This handler therefore
    supplies the price, and refuses unless it is proven fresh by the SAME guard
    the engine applies to every tick it accepts — `risk.lookahead_guard.live_guard`
    (`max_staleness_seconds`, `max_future_seconds`) — re-applied at order time,
    because a tick that was fresh when it arrived ages. A tick with no timestamp
    is refused here: `live_guard.validate_tick` lets one through, and an age that
    cannot be measured is not a fresh one.

    Other thresholds exist and are deliberately not used: `RISK_MAX_TICK_STALENESS_S`
    (5 s, risk-manager signal sizing) and `PAPER_PRICE_STALE_SECONDS` (120 s, the
    paper broker's own fill check).
    """
    getter = getattr(engine, "get_last_tick", None)
    if not callable(getter):
        return None, "the engine has no tick source"
    try:
        tick = getter(symbol)
    except Exception as exc:
        return None, f"the tick read failed ({exc})"
    if tick is None:
        return None, f"no validated tick for {symbol}"

    from risk.lookahead_guard import _extract_price, _extract_tick_ts, live_guard

    stamp = _extract_tick_ts(tick)
    if stamp is None:
        return None, "the tick carries no timestamp, so its age is unknown"
    age = time.time() - stamp
    if age > live_guard.max_staleness_seconds:
        return None, f"stale tick: {age:.1f}s old (max {live_guard.max_staleness_seconds:g}s)"
    if -age > live_guard.max_future_seconds:
        return None, f"tick timestamp is {-age:.1f}s in the future"
    try:
        live_guard.validate_tick(tick, symbol=str(symbol))
    except Exception as exc:
        return None, f"tick rejected by LiveTradingGuard ({exc})"
    price = _extract_price(tick)
    if price is None or not math.isfinite(price) or price <= 0:
        return None, "the tick has no usable price"
    return float(price), ""


def place_order(*, symbol: str, side: str, quantity: float, order_type: str = "MARKET", **_: Any) -> dict[str, Any]:
    """Place an order with the broker of the running execution engine.

    Reached through the ToolBus only with a registry-issued approval AND live
    mode, which nothing in production issues today. The handler is still a plain
    importable function, so it checks for itself, in this order, and refuses on
    the first failure: a broker exists; a reference price proven fresh by the
    engine's tick guard; the engine's position source; `PreTradeGate` (kill
    switch, halt, size, exposure, per-trade cap). Then it calls the broker,
    bounded by `BROKER_CALL_TIMEOUT_S`, and reports only what the broker said.

    `outcome` is "placed", "refused" or "unknown". An unknown outcome carries no
    `order_placed` key, `retry_safe: False`, and tells the caller not to retry.

    What it does NOT do that `POST /api/trading/orders` does: it trades the
    process-wide engine broker rather than the caller's own account, and skips
    the subscription, trading-pause, synthetic-data, live-deployment and
    authority-ladder gates, the safety kernel, the Idempotency-Key, the decision
    ledger, the compliance record, the order-intent journal and the fill
    bookkeeping (`_record_fill`: position manager, notifications, learner
    feedback). It is not evidence of live readiness.
    """
    engine = _resolve_engine()
    broker = _broker_of(engine)
    if broker is None:
        return {"available": False, "reason": "no_broker_configured"}

    price, price_problem = _fresh_reference_price(engine, str(symbol))
    if price is None:
        return _refused(f"reference_price_unavailable: {price_problem}")
    position_source = getattr(engine, "_position_manager", None)
    if position_source is None:
        # The engine passes its position manager to the gate; without one the
        # gate falls back to the risk manager's list, which production does not
        # populate, and the exposure check would read an empty book.
        return _refused("positions_unavailable: the engine has no position manager, so exposure cannot be checked")

    # RISK AUTHORIZATION IS NOT APPROVAL.
    #
    # The docstring used to say this handler is safe because the ToolBus enforces
    # the LIVE_TRADING gate before it is reached. That is true of the ToolBus and
    # false of the handler: `ai.departments.markets_execution.place_order` is a
    # plain function, importable and callable by anything in the process, and the
    # approval flag on the registry entry is a property of the registry entry.
    # Measured before this check, on a 10,000-equity paper account:
    #
    #     ME.place_order(symbol="XAUUSD", side=BUY, quantity=500.0)
    #     -> position after: 500.0
    #     -> notional: 1,012,362.24 on 10,000 equity
    #
    # 101x notional, filled, no risk check anywhere. Approval answers "may this
    # agent act at all"; the pre-trade gate answers "may this order go to market".
    # An approved agent placing an unapproved SIZE is the bypass, and it is not
    # hypothetical — it is the shape of every rogue-trader incident on record.
    #
    # The gate is imported locally and failure is CLOSED: if the risk module
    # cannot be loaded, the order is refused. A risk check that disables itself
    # when it is inconvenient is not a risk check.
    try:
        from risk.manager import get_risk_manager
        from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

        # The engine builds `PreTradeGate(self._risk, position_source=self._position_manager)`.
        # This passes the same position source. The risk manager is the process
        # singleton `get_risk_manager()`, which is not necessarily the engine's
        # own `_risk`. The price is the fresh tick above, so the number proven
        # fresh is the number the size limits are computed from.
        gate = PreTradeGate(get_risk_manager(), position_source=position_source)
        gate.check(
            GateOrder(
                symbol=str(symbol),
                side=str(getattr(side, "value", side)).upper(),
                quantity=float(quantity),
                price=price,
                strategy_id="markets_execution",
                metadata={"source": "ai.departments.markets_execution", "reference_price": price},
            )
        )
    except TradeBlockedError as blocked:
        logger.warning("pre-trade gate blocked a department order: %s", blocked)
        return _refused(f"risk_blocked: {blocked}")
    except Exception as exc:
        logger.error("pre-trade gate unavailable, refusing the order: %s", exc)
        return _refused(f"risk_unavailable: {exc}")

    # Standing limits (owner decision 2026-12-13): with live-order approvals on, a live
    # order must fit the limits in force for this department, or nothing is sent. Paper
    # and the switch off are unchanged. A limit check that cannot run refuses.
    try:
        from core.live_order_gate import engine_order_refusal_sync
        from risk.manager import get_risk_manager as _get_rm

        limit_refusal = engine_order_refusal_sync(
            source="markets_execution",
            brokers=broker,
            symbol=symbol,
            side=str(getattr(side, "value", side)),
            quantity=quantity,
            risk_manager=_get_rm(),
        )
    except Exception as exc:
        logger.error("standing-limit check unavailable, refusing the order: %s", exc)
        return _refused(f"engine_limit_unavailable: {exc}")
    if limit_refusal is not None:
        return _refused(limit_refusal)

    # THE RETURN VALUE MUST MATCH WHAT HAPPENED.
    #
    # Once the broker has been asked, only its answer can say "not placed". A
    # timeout, a reset or any other failure from here on is UNKNOWN — the meaning
    # of `api/trading.py::OrderOutcomeUnknown` — because the venue may have
    # accepted the order before the failure. Reporting `order_placed: False`
    # there tells a caller to retry, which is how one order becomes two.
    try:
        result = _run_async(
            lambda: broker.place_order(
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
            )
        )
    except BrokerOutcomeUnknown as exc:
        logger.error("markets_execution.place_order: outcome unknown (%s)", exc)
        return _unknown(str(exc))
    except Exception as exc:
        if _is_designed_refusal(exc):
            logger.warning("markets_execution.place_order refused by the broker before submission: %s", exc)
            return _refused(f"broker_refused_before_submission: {exc}")
        logger.error("markets_execution.place_order: broker call failed, outcome unknown: %s", exc)
        return _unknown(f"the broker call failed after the order was sent ({type(exc).__name__}: {exc})")

    return _read_place_answer(result)


def _kill_switch() -> Any | None:
    """The process kill switch singleton, or None when it cannot be loaded."""
    try:
        from kill_switch import kill_switch as switch

        return switch
    except Exception as exc:
        logger.error("markets_execution: kill switch unavailable (%s)", exc)
        return None


def _kill_switch_refusal() -> str | None:
    """The reason to refuse, or None. Mirrors `api/trading.py::_check_kill_switch`.

    That function refuses when the switch is active AND when it cannot be read
    (missing singleton or `is_active()` raising), and `cancel_order_for_user`
    calls it first, before it even looks for a broker. So a cancel is refused
    while the switch is active, although a cancel usually reduces risk: that is
    the route's deliberate choice and this handler matches it rather than being
    easier to use than the route.
    """
    switch = _kill_switch()
    try:
        if switch is None:
            raise RuntimeError("kill switch unavailable")
        active = switch.is_active()
    except Exception as exc:
        logger.error("markets_execution: kill switch check unavailable, refusing: %s", exc)
        return f"kill switch check unavailable: {exc}"
    if active:
        return f"kill switch active: {getattr(switch, 'reason', None) or 'no reason recorded'}"
    return None


def cancel_order(*, order_id: str, **_: Any) -> dict[str, Any]:
    """Cancel a working order, reporting only what the broker confirmed.

    Refused first, before any broker lookup, when the kill switch is active or
    cannot be read: the same check, in the same place, as
    `api/trading.py::cancel_order_for_user`.

    The answer is read with `brokers.cancel_outcome.interpret_cancel_result`, the
    rule `api/trading.py::cancel_order_for_user` uses: `order_cancelled: True`
    only on an explicit confirmation, `False` on an explicit refusal, and no
    `order_cancelled` key at all when the outcome is unknown (`None`, `{}`, an
    unknown status, a timeout or a failure after the request was sent).
    """
    from execution.broker_answers import cancel_ack_outcome

    refusal = _kill_switch_refusal()
    if refusal is not None:
        return {"available": True, "outcome": "refused", "order_cancelled": False, "reason": refusal}

    broker = _resolve_broker()
    if broker is None:
        return {"available": False, "reason": "no_broker_configured"}

    try:
        result = _run_async(lambda: broker.cancel_order(order_id))
    except Exception as exc:
        logger.error("markets_execution.cancel_order: outcome unknown (%s)", exc)
        return _unknown(
            f"the cancel request failed after it was sent ({type(exc).__name__}: {exc}); the order may "
            "still be working: check its status"
        )

    outcome = cancel_ack_outcome(result)
    if outcome == "confirmed":
        return {"available": True, "outcome": "cancelled", "order_cancelled": True, "result": result}
    if outcome == "refused":
        return {
            "available": True,
            "outcome": "not_cancelled",
            "order_cancelled": False,
            "reason": (
                "the broker did not confirm the cancellation; the order may still be working or may "
                "already have filled. Check its status before retrying."
            ),
            "result": repr(result),
        }
    return _unknown(
        f"the broker's cancel answer ({type(result).__name__}) does not say whether the order is gone; "
        "check its status",
        result=repr(result),
    )


def shadow_place_order(**kwargs: Any) -> dict[str, Any]:
    """What placing this order WOULD do, with the risk gate's verdict.

    `ai/execution_shadow` imports no broker and no OMS, so this cannot reach an
    order however it is called. Kept as a separate action rather than a
    `dry_run` flag on the live one: a flag is one changed default away from a
    live order, two handlers cannot be confused for each other by a config edit.

    The import is local because the module is optional at import time — a
    deployment without the shadow path should lose this tool, not the
    department.
    """
    from ai.execution_shadow import shadow_place_order as _shadow_place_order

    return _shadow_place_order(**kwargs)


def shadow_cancel_order(**kwargs: Any) -> dict[str, Any]:
    """What cancelling this order WOULD do. Sends nothing, changes no position."""
    from ai.execution_shadow import shadow_cancel_order as _shadow_cancel_order

    return _shadow_cancel_order(**kwargs)
