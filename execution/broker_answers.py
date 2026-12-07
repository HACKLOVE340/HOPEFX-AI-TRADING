# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read a broker's answer from packages that may not import ``brokers``.

``ai`` may import ``execution`` but not ``brokers`` (package_register.toml), and
the single rule for reading a venue's answer is
``brokers/cancel_outcome.py::interpret_broker_ack``. These forwarders reach it
without restating it: each returns ``"confirmed"``, ``"refused"`` or
``"unknown"``. Used by ``ai/departments/markets_execution.py``.
"""

from __future__ import annotations

from typing import Any

__all__ = ["ack_outcome", "cancel_ack_outcome", "close_ack_outcome", "is_designed_order_refusal"]


def ack_outcome(raw: Any, confirmed: frozenset[str], refused: frozenset[str]) -> str:
    """``brokers.cancel_outcome.interpret_broker_ack`` for packages that may import
    ``execution`` but not ``brokers`` (``ai``; package_register.toml).

    Returns ``"confirmed"``, ``"refused"`` or ``"unknown"``. The rule is not
    restated here: this only forwards to the single reader and names its answer.
    """
    from brokers.cancel_outcome import CancelOutcome, interpret_broker_ack

    outcome = interpret_broker_ack(raw, confirmed, refused)
    if outcome is CancelOutcome.CONFIRMED:
        return "confirmed"
    if outcome is CancelOutcome.REFUSED:
        return "refused"
    return "unknown"


def cancel_ack_outcome(raw: Any) -> str:
    """``brokers.cancel_outcome.interpret_cancel_result``, named the same way as ``ack_outcome``."""
    from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

    outcome = interpret_cancel_result(raw)
    if outcome is CancelOutcome.CONFIRMED:
        return "confirmed"
    if outcome is CancelOutcome.NOT_CANCELLED:
        return "refused"
    return "unknown"


def close_ack_outcome(raw: Any) -> str:
    """``ack_outcome`` for a ``close_position`` answer, with the close vocabulary
    (``brokers.cancel_outcome.CLOSE_CONFIRMED`` / ``CLOSE_REFUSED``). Used by
    ``brain/brain.py``, which may import ``execution`` but not ``brokers``.
    """
    from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED

    return ack_outcome(raw, CLOSE_CONFIRMED, CLOSE_REFUSED)


def is_designed_order_refusal(exc: BaseException) -> bool:
    """True only for a broker exception that proves no order was submitted.

    The paper broker's ``StalePriceError``, which ``api/trading.py::_route_to_broker``
    also treats as a refusal: it declines before any order exists. Every other
    exception from an order call leaves the outcome unknown.
    """
    try:
        from brokers.paper_trading import StalePriceError
    except Exception:  # pragma: no cover - without the class nothing is proven
        return False
    return isinstance(exc, StalePriceError)
