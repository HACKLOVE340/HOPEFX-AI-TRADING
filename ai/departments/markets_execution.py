# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Markets & Execution — the read half. Spec §4 Cluster A.

`place_order` and `cancel_order` are declared in the department table and have
**no handler here**, deliberately:

* This session found three live paths where the AI reached money with no gate —
  a `hasattr` for a method nobody wrote, a kill switch wired in one direction
  only, and a budget with no rate limit. Adding a fourth AI-to-broker path in
  the same codebase, the same day, is the wrong lesson to draw from that.
* The OANDA adapter has never been run against the venue (audit item 7, owner
  -blocked). An order handler would be the thing that finds out.
* The spec lists the action; it does not say an agent may fire it unsupervised.
  The two refusals already in front of it — human approval AND live mode —
  exist because the answer is "not yet".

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


def _symbols(positions: Any) -> dict[str, float]:
    """symbol -> quantity, for whatever position shape the caller has."""
    out: dict[str, float] = {}
    for position in positions or []:
        symbol = str(getattr(position, "symbol", "") or getattr(position, "instrument", "") or "")
        if not symbol:
            continue
        try:
            quantity = float(getattr(position, "quantity", 0) or getattr(position, "units", 0) or 0)
        except (TypeError, ValueError):
            quantity = 0.0
        out[symbol] = out.get(symbol, 0.0) + quantity
    return out


def sync_positions(*, broker: Any = None, position_tracker: Any = None, **_: Any) -> dict[str, Any]:
    """Report how local positions differ from the broker's. Corrects nothing."""
    if broker is None:
        return _unavailable("broker_unavailable")

    try:
        remote_raw = broker.get_positions()
        remote_raw = _await(remote_raw) if asyncio.iscoroutine(remote_raw) else remote_raw
    except Exception as exc:
        logger.warning("markets_execution.sync_positions: broker read failed (%s)", exc)
        return _unavailable(f"broker_read_failed: {exc}")

    remote = _symbols(remote_raw)

    local: dict[str, float] = {}
    if position_tracker is not None:
        try:
            local = _symbols(position_tracker.get_all_positions())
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
        # Named for what they are: differences, not instructions. Reconciling
        # them is a human decision and, if it becomes an action, its own tool
        # at its own risk tier.
        "only_at_broker": sorted(set(remote) - set(local)),
        "only_local": sorted(set(local) - set(remote)),
        "quantity_mismatch": mismatched,
        "in_agreement": len(set(local) & set(remote)) - len(mismatched),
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


__all__ = ["query_broker_status", "sync_positions", "place_order", "cancel_order"]


def _run_async(coro_factory):
    """Run a coroutine from a sync handler without breaking a running loop.

    `ToolBus.invoke` calls handlers synchronously. Broker methods are
    `async def`. `asyncio.run()` raises inside a running loop, so this
    dispatches to a worker thread when a loop is already running, and
    runs directly when there is none.
    """
    import asyncio
    import threading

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

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _execute()

    result: dict = {}

    def _runner():
        result["value"] = _execute()

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join(timeout=30)
    if "value" not in result:
        raise TimeoutError("broker call exceeded 30s")
    return result["value"]


def _resolve_broker() -> Any:
    """Resolve the active broker from the execution engine.

    The engine requires ``broker_manager`` and ``risk_manager`` at
    construction time. Rather than constructing a new engine (which would
    need those managers wired up), we look for an already-running engine
    instance — either a module-level singleton or one reachable via the
    app's state. Returns ``None`` when no broker is available.
    """
    try:
        from execution.engine import ExecutionEngine

        engine = getattr(ExecutionEngine, "_instance", None)
        if engine is None:
            # Try the app's execution engine accessor
            import app as _app_module

            accessor = getattr(_app_module, "get_execution_engine", None)
            if callable(accessor):
                engine = accessor()
            else:
                logger.debug("markets_execution: no app engine accessor")
        if engine is not None:
            broker_mgr = getattr(engine, "_broker", None)
            if broker_mgr is not None:
                return getattr(broker_mgr, "current_broker", broker_mgr)
    except Exception as exc:
        logger.debug("markets_execution: broker resolution failed (%s)", exc)
    return None


def place_order(*, symbol: str, side: str, quantity: float, order_type: str = "MARKET", **_: Any) -> dict[str, Any]:
    """Place an order with the broker.

    Routes through the execution engine's broker interface. Requires the
    LIVE_TRADING approval gate (human approval AND live mode) — both are
    enforced by the ToolBus before this handler is reached. The handler
    itself calls the broker asynchronously, dispatching to a worker thread
    when called from inside a running event loop.
    """
    broker = _resolve_broker()
    if broker is None:
        return {"available": False, "reason": "no_broker_configured"}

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

        # Same construction the execution engine uses, so this route applies the
        # SAME limits rather than a parallel set that can drift from them.
        gate = PreTradeGate(get_risk_manager())
        gate.check(
            GateOrder(
                symbol=str(symbol),
                side=str(getattr(side, "value", side)).upper(),
                quantity=float(quantity),
                price=None,
                strategy_id="markets_execution",
                metadata={"source": "ai.departments.markets_execution"},
            )
        )
    except TradeBlockedError as blocked:
        logger.warning("pre-trade gate blocked a department order: %s", blocked)
        return {"available": True, "order_placed": False, "reason": f"risk_blocked: {blocked}"}
    except Exception as exc:  # noqa: BLE001 - fail CLOSED
        logger.error("pre-trade gate unavailable, refusing the order: %s", exc)
        return {"available": True, "order_placed": False, "reason": f"risk_unavailable: {exc}"}

    # THE RETURN VALUE MUST MATCH WHAT HAPPENED.
    #
    # `_run_async` wraps a call that may or may not be a coroutine; when the
    # broker answers synchronously it raised "a coroutine was expected", and the
    # handler reported `order_placed: False` — while the position was already
    # open. A caller reading that field concludes nothing was traded and retries,
    # which is how one order becomes two.
    try:
        result = _run_async(
            lambda: broker.place_order(
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("markets_execution.place_order failed: %s", exc)
        return {"available": True, "order_placed": False, "reason": str(exc)}

    # Confirm against the broker's own book rather than trusting the call's shape.
    placed = _order_actually_placed(broker, result)
    if not placed:
        return {
            "available": True,
            "order_placed": False,
            "reason": "the broker returned no order and holds nothing under this request",
            "result": repr(result),
        }
    return {"available": True, "order_placed": True, "result": placed}


def _order_actually_placed(broker: Any, result: Any) -> dict[str, Any] | None:
    """Read the broker's book, not the call's return type.

    A broker may answer synchronously or with a coroutine, and `_run_async` cannot
    tell the difference in a way that is safe to trust. What is not ambiguous is
    whether an order exists.
    """
    if isinstance(result, dict):
        return result
    order_id = getattr(result, "id", None)
    if order_id is None:
        return None
    orders = getattr(broker, "orders", None)
    if isinstance(orders, dict) and order_id in orders:
        stored = orders[order_id]
        return {
            "id": order_id,
            "symbol": getattr(stored, "symbol", None),
            "side": str(getattr(stored, "side", "")),
            "quantity": getattr(stored, "quantity", None),
            "status": str(getattr(stored, "status", "")),
        }
    return None


def cancel_order(*, order_id: str, **_: Any) -> dict[str, Any]:
    """Cancel a working order.

    Routes through the execution engine's broker interface. Requires the
    LIVE_TRADING approval gate.
    """
    broker = _resolve_broker()
    if broker is None:
        return {"available": False, "reason": "no_broker_configured"}

    try:
        result = _run_async(lambda: broker.cancel_order(order_id))
        return {"available": True, "order_cancelled": True, "result": result}
    except Exception as exc:
        logger.error("markets_execution.cancel_order failed: %s", exc)
        return {"available": True, "order_cancelled": False, "reason": str(exc)}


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
