"""Standing limits on the live orders the platform sends by itself.

A person's live order needs an approval for that exact order
(``ai/authority/live_order_queue.py``). Orders the engines send by themselves never
reached that check: the root engine, the signal engine, ``TradeExecutor``,
``SmartRouter``, the FIX router, the order manager, ``BrokerManager`` and the
markets-execution department all call the broker directly. With the queue switched
on, an automated order could reach a live venue that a person's identical order
could not.

The engines trade too often for a person to approve each order, so (owner decision,
2026-12-13) a live engine order is checked against **standing limits** for its
strategy instead (``ai/authority/engine_limits.py``): the symbols it may trade, a cap
on one order, on the open position per symbol and on the day's loss, until they
expire. ``engine_order_refusal`` is that check, failing closed:

* Switch off (``HOPEFX_LIVE_ORDER_APPROVALS`` is anything but ``on``): no change,
  ``None``.
* Every broker the order could reach is the paper broker: ``None``. Paper and
  backtest trading are unchanged.
* Otherwise the order must fit the limits in force for *source*. No limits in force
  (the default), an expired or revoked set, a symbol they do not cover, an order or
  position or day's loss over a cap, or an input that could not be measured: refused,
  logged CRITICAL and written to the decision ledger as a first-class refusal.

It is called immediately before the broker call, after each path's own kill-switch,
risk and release checks, so those still run first. It never refuses a close: closing
reduces exposure, and the close paths do not call it.
"""

from __future__ import annotations

import inspect
import logging
import os
import threading
from decimal import Decimal, InvalidOperation
from typing import Any, Final

logger = logging.getLogger(__name__)

#: The control named in every refusal, in the log and in the decision ledger.
ENGINE_GATE: Final = "engine_standing_limits"

_lock = threading.Lock()
_refused_count = 0


def queue_on() -> bool:
    """Read the switch through the queue module, so there is one definition.

    If that module cannot be imported, read the same variable directly: a broken
    import must not turn the gate off.
    """
    try:
        from ai.authority.live_order_queue import queue_mode
    except Exception as exc:  # fail closed on the switch's own definition
        logger.error("engine limits: queue module unavailable (%s); reading the switch directly", exc)
        return os.getenv("HOPEFX_LIVE_ORDER_APPROVALS", "off").strip().lower() == "on"
    return queue_mode() == "on"


def is_paper_broker(broker: Any) -> bool:
    """True only for the paper broker. Anything else, ``None`` included, is live."""
    if broker is None:
        return False
    try:
        from brokers.paper_trading import PaperTradingBroker
    except Exception as exc:  # cannot prove it is paper, so it is not
        logger.error("engine limits: paper broker class unavailable (%s); treating the broker as live", exc)
        return False
    return isinstance(broker, PaperTradingBroker)


def candidates(brokers: Any) -> list[Any]:
    """The brokers an order could reach: one broker, a list, or a ``{name: broker}`` dict."""
    if isinstance(brokers, dict):
        return list(brokers.values())
    if isinstance(brokers, (list, tuple, set, frozenset)):
        return list(brokers)
    return [brokers]


def _norm(symbol: Any) -> str:
    return str(symbol or "").strip().upper().replace("/", "").replace("_", "").replace("-", "")


def _field(item: Any, *names: str) -> Any:
    for name in names:
        value = item.get(name) if isinstance(item, dict) else getattr(item, name, None)
        if value is not None:
            return value
    return None


def open_quantity_of(positions: Any, symbol: Any) -> Decimal | None:
    """Gross open quantity on *symbol* across *positions*, or ``None`` if unreadable.

    Gross (every position's size added, whatever its side) can only overstate the
    exposure, so a limit check on it can only refuse more, never less.
    """
    if positions is None or isinstance(positions, (str, bytes)):
        return None
    if isinstance(positions, dict):
        positions = list(positions.values())
    try:
        items = list(positions)
    except TypeError:
        return None
    want = _norm(symbol)
    total = Decimal(0)
    for item in items:
        if _norm(_field(item, "symbol", "instrument")) != want:
            continue
        raw = _field(item, "quantity", "units", "size", "volume", "qty")
        try:
            amount = Decimal(repr(raw)) if isinstance(raw, float) else Decimal(str(raw))
        except (InvalidOperation, ValueError):
            return None
        if not amount.is_finite():
            return None
        total += abs(amount)
    return total


def _daily_pnl(risk_manager: Any) -> Any:
    if risk_manager is None:
        return None
    try:
        return risk_manager.daily_pnl
    except Exception as exc:  # unmeasured, which refuses
        logger.error("engine limits: daily P&L unreadable (%s)", exc)
        return None


def _positions_sync(broker: Any) -> Any:
    getter = getattr(broker, "get_positions", None)
    if not callable(getter):
        return None
    result = getter()
    if inspect.isawaitable(result):
        if inspect.iscoroutine(result):
            result.close()
        return None  # a synchronous caller cannot wait for it: unmeasured
    return result


async def _positions_async(broker: Any) -> Any:
    getter = getattr(broker, "get_positions", None)
    if not callable(getter):
        return None
    result = getter()
    if inspect.isawaitable(result):
        result = await result
    return result


def _decide(
    *,
    source: str,
    live: list[Any],
    symbol: Any,
    side: Any,
    quantity: Any,
    held: Decimal | None,
    daily_pnl: Any,
) -> str | None:
    try:
        from ai.authority import engine_limits

        reason = engine_limits.check(
            strategy=source, symbol=symbol, quantity=quantity, open_quantity=held, daily_pnl=daily_pnl
        )
    except Exception as exc:  # a limit check that cannot run is a refusal
        reason = f"engine_limit:check_failed:{type(exc).__name__}"
    if reason is None:
        return None

    global _refused_count
    with _lock:
        _refused_count += 1
    logger.critical(
        "LIVE ENGINE ORDER REFUSED by %s | source=%s symbol=%s side=%s quantity=%s reason=%s",
        ENGINE_GATE,
        source,
        symbol,
        side,
        quantity,
        reason,
    )
    try:
        from ai.ledger import decisions
        from ai.policy import roles

        decisions.refuse(
            actor=f"engine:{source}",
            actor_kind="system",
            authority_tier=roles.EXECUTE,
            context=f"live engine order {side} {quantity} {symbol}",
            options=("send", "refuse"),
            by=ENGINE_GATE,
            evidence={
                "source": str(source),
                "symbol": str(symbol),
                "side": str(side),
                "quantity": str(quantity),
                "reason": reason,
                "live_brokers": [type(b).__name__ for b in live],
            },
        )
    except Exception as exc:  # the refusal stands even if the record fails
        logger.error("engine limits: could not record the refusal in the decision ledger: %s", exc)
    return reason


def _live(brokers: Any) -> list[Any] | None:
    """``None`` when the order may pass without limits (switch off, or paper only)."""
    if not queue_on():
        return None
    found = candidates(brokers)
    if found and all(is_paper_broker(b) for b in found):
        return None
    return [b for b in found if not is_paper_broker(b)] or found


def _held_from(position_lists: list[Any], symbol: Any) -> Decimal | None:
    total = Decimal(0)
    for positions in position_lists:
        part = open_quantity_of(positions, symbol)
        if part is None:
            return None
        total += part
    return total


async def engine_order_refusal(
    *,
    source: str,
    brokers: Any,
    symbol: Any,
    side: Any,
    quantity: Any,
    risk_manager: Any = None,
) -> str | None:
    """``None`` to let this engine order through, else the refusal reason.

    *source* is the strategy the standing limits are kept under. The open position is
    read from every live broker the order could reach (``get_positions``); today's P&L
    is the risk manager's ``daily_pnl``. Anything unmeasured refuses.
    """
    live = _live(brokers)
    if live is None:
        return None
    try:
        lists = [await _positions_async(b) for b in live]
    except Exception as exc:  # unmeasured, which refuses
        logger.error("engine limits: positions unreadable for %s (%s)", source, exc)
        lists = [None]
    return _decide(
        source=source,
        live=live,
        symbol=symbol,
        side=side,
        quantity=quantity,
        held=_held_from(lists, symbol),
        daily_pnl=_daily_pnl(risk_manager),
    )


def engine_order_refusal_sync(
    *,
    source: str,
    brokers: Any,
    symbol: Any,
    side: Any,
    quantity: Any,
    risk_manager: Any = None,
) -> str | None:
    """``engine_order_refusal`` for a synchronous caller. A broker whose positions can
    only be awaited cannot be measured here, so its orders are refused."""
    live = _live(brokers)
    if live is None:
        return None
    try:
        lists = [_positions_sync(b) for b in live]
    except Exception as exc:  # unmeasured, which refuses
        logger.error("engine limits: positions unreadable for %s (%s)", source, exc)
        lists = [None]
    return _decide(
        source=source,
        live=live,
        symbol=symbol,
        side=side,
        quantity=quantity,
        held=_held_from(lists, symbol),
        daily_pnl=_daily_pnl(risk_manager),
    )


def refused_count() -> int:
    """How many engine orders this process refused."""
    with _lock:
        return _refused_count


def reset_for_testing() -> None:
    global _refused_count
    with _lock:
        _refused_count = 0
