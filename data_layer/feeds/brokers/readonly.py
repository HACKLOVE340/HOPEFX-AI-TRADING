# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A read-only view of a broker connection.

The feed pipeline receives broker objects that can also place orders. Each
adapter wraps its broker in :class:`ReadOnlyBroker`, which exposes only the
attribute names the adapter declares (its quote method and status fields).
Any other name, ``place_order`` included, raises :class:`OrderPathBlocked`, so
no code in this package can reach an order path by accident.
"""

from __future__ import annotations

from typing import Any, Iterable

#: Names that are never exposed, whatever an adapter declares.
FORBIDDEN_NAMES = frozenset(
    {
        "place_order",
        "place_market_order",
        "place_limit_order",
        "submit_order",
        "cancel_order",
        "cancel_all_orders",
        "modify_order",
        "close_position",
        "close_all_positions",
        "partial_close",
        "create_order",
    }
)


class OrderPathBlocked(AttributeError):
    """Raised when feed code asks a broker for anything but its declared reads."""


class ReadOnlyBroker:
    __slots__ = ("_broker", "_allowed", "_label")

    def __init__(self, broker: Any, allowed: Iterable[str], label: str) -> None:
        allowed = frozenset(allowed)
        bad = allowed & FORBIDDEN_NAMES
        if bad:
            raise ValueError(f"{label}: order methods cannot be exposed to the feed: {sorted(bad)}")
        object.__setattr__(self, "_broker", broker)
        object.__setattr__(self, "_allowed", allowed)
        object.__setattr__(self, "_label", label)

    def __getattr__(self, name: str) -> Any:
        if name in FORBIDDEN_NAMES or name not in self._allowed:
            raise OrderPathBlocked(f"{self._label}: '{name}' is not a declared read for the feed")
        return getattr(self._broker, name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise OrderPathBlocked(f"{self._label}: the feed cannot change the broker")

    def has(self, name: str) -> bool:
        return name in self._allowed and hasattr(self._broker, name)
