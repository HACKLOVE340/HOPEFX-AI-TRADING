# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A venue the risk gates can measure, for tests that are not themselves about the gates.

`PATCH /api/trading/orders/{id}` and the GraphQL `modifyOrder` mutation run `_run_modify_risk_check`
before the broker is asked to do anything. It refuses (503) rather than guess when it cannot anchor the
change to a position, cannot identify which exposure the order belongs to, or cannot read the account's
equity — which is the correct financial behaviour and the subject of
`tests/integration/test_modify_order_risk_gate.py`.

Every *other* test that drives those routes through a bare `MagicMock` venue is therefore refused
before it reaches the thing it means to assert. A mock answers `get_positions()` with another mock and
`position_state_unknown()` with something that is not a `(bool, str)` pair, and to the gate that looks
exactly like a broker that cannot be reached. The fix is not to relax the gate or to skip it: it is to
give the venue the three answers it needs, so the assertion under test still runs against the real
route. That is what this helper does, and it lives here because two files need it.

The ceiling is deliberately enormous (`0.99`): these tests are about broker answers, not about limits,
and a permissive ceiling means a permit here cannot be confused with the gate's judgement. The
stop-distance refusals are asserted with real numbers in the gate's own file.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from brokers.base import AccountInfo, OrderSide, Position
from risk.manager import RiskConfig, RiskManager

EQUITY = 10_000.0
ENTRY = 2_000.0


def measurable_venue(
    broker: Any,
    order_id: str = "ord-1",
    *,
    symbol: str = "XAUUSD",
    entry: float = ENTRY,
    stop_loss: float | None = 1_950.0,
    quantity: float = 1.0,
    max_position_size_pct: float = 0.99,
) -> RiskManager:
    """Configure `broker` to answer the gate's questions and return the manager to install on `app_state`.

    Mutates the caller's broker on purpose: the route resolves the venue from `core.account_registry`
    / `_resolve_account`, so the object the test injects is the object that gets asked, and a
    `side_effect` the test already installed (a raising `modify_order`, say) is left exactly as it was.
    """
    manager = RiskManager(
        config=RiskConfig(max_position_size_pct=max_position_size_pct),
        initial_balance=EQUITY,
    )
    broker.get_positions = MagicMock(
        return_value=[
            Position(
                symbol=symbol,
                side=OrderSide.BUY,
                quantity=quantity,
                entry_price=entry,
                current_price=entry,
                unrealized_pnl=0.0,
                stop_loss=stop_loss,
                id=order_id,
            )
        ]
    )
    broker.get_account_info = MagicMock(
        return_value=AccountInfo(
            balance=EQUITY,
            equity=EQUITY,
            margin_used=0.0,
            margin_available=EQUITY,
            positions_count=1,
        )
    )
    broker.get_market_price = MagicMock(return_value=entry)
    # Answered explicitly because an unconfigured `MagicMock` answers `get_order` with another mock,
    # and the gate reads `str(record.symbol)` off it — a real-looking non-empty string of the form
    # "<MagicMock id=…>". The gate then filters positions by that invented symbol, finds none, and
    # refuses with "identifies none of them". A mock that invents a value is indistinguishable from a
    # venue that sent a malformed one, which is precisely why the gate refuses instead of guessing.
    broker.get_order = MagicMock(return_value=None)
    # `_risk_authority_for` swaps an isolated account onto the manager attached to its own broker, so
    # this is the instance the gate actually consults; `app_state.risk_manager` stays as the platform
    # half of the disjunctive latch probe.
    broker._personal_risk_manager = manager
    return manager


def gated_state(broker: Any, order_id: str = "ord-1", **kwargs: Any) -> Any:
    """A `SimpleNamespace` app_state with a risk manager the modify gate accepts."""
    from types import SimpleNamespace

    return SimpleNamespace(broker=broker, risk_manager=measurable_venue(broker, order_id, **kwargs))
